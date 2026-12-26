import SwiftUI
import WebKit

/// The pages behind the eye (26 Dec, the user: "Projects, rules, insights and settings: Behind the eye, top left").
enum EyePage: String, CaseIterable, Identifiable {
    case projects, rules, insights, settings
    var id: String { rawValue }
    var title: String {
        switch self {
        case .projects: "Projects & exams"
        case .rules: "Rules"
        case .insights: "Insights"
        case .settings: "Settings"
        }
    }
    var note: String {
        switch self {
        case .projects: "What each still needs, step by step"
        case .rules: "How your week is planned"
        case .insights: "Where your time goes"
        case .settings: "Look, calendars, hours"
        }
    }
    var icon: String {
        switch self {
        case .projects: "flag"
        case .rules: "slider.horizontal.3"
        case .insights: "chart.bar"
        case .settings: "gearshape"
        }
    }
}

/// One of them: the Mac's own page, drawn here from the app's files, answered by your Mac (Pages.swift). It shows once it
/// has something to look at.
struct PagesView: View {
    let page: EyePage
    @ObservedObject var pages: Pages
    let today: String
    @EnvironmentObject var phone: Phone
    @EnvironmentObject var place: Place
    @State private var drawn = false

    var body: some View {
        VStack(spacing: 0) {
            if let asOf = pages.asOf, let s = phone.shown {
                Text("Your Mac isn’t answering. This is from \(s.words.startWhen(Words.localNow(s.timezone, at: asOf), today: today)).")
                    .font(.footnote).foregroundStyle(.secondary)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 16).padding(.vertical, 8)
                    .accessibilityIdentifier("page.asOf")
            }
            PagesWeb(page: page, pages: pages, drawn: { drawn = true }, go: { link in place.go(to: link, phone.shown, today: today) })
                .opacity(drawn ? 1 : 0)
                .ignoresSafeArea(.container, edges: .bottom)
        }
        .background(Look.desk.ignoresSafeArea())
        .navigationTitle(page.title)
        .navigationBarTitleDisplayMode(.inline)
        .accessibilityIdentifier("page.\(page.rawValue)")
    }
}

/// The page itself, in a web view that reaches nothing but the app: its files are the app's, what it asks goes to `pages`.
private struct PagesWeb: UIViewRepresentable {
    let page: EyePage
    let pages: Pages
    let drawn: () -> Void
    let go: (String) -> Void

    func makeCoordinator() -> PagesHost { PagesHost(pages: pages) }

    func makeUIView(context: Context) -> WKWebView {
        let host = context.coordinator
        let given = WKWebViewConfiguration()
        given.setURLSchemeHandler(host, forURLScheme: PagesHost.scheme)
        given.userContentController.addScriptMessageHandler(host, contentWorld: .page, name: "fridayPages")
        if Clock.shift != 0 {  // a screen test's Friday lives on another day, and so does its page
            let ahead = "{ const D = Date, by = \(Clock.shift * 60_000); window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + by) } static now() { return D.now() + by } } }"
            given.userContentController.addUserScript(WKUserScript(source: ahead, injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let web = WKWebView(frame: .zero, configuration: given)
        web.navigationDelegate = host
        web.isOpaque = false
        web.backgroundColor = .clear
        web.scrollView.backgroundColor = .clear
        web.scrollView.bounces = false  // its columns scroll, not the page
        web.scrollView.contentInsetAdjustmentBehavior = .never
        #if DEBUG
        web.isInspectable = true
        #endif
        (host.drawn, host.go) = (drawn, go)
        pages.opened()
        pages.heard = { [weak web] in web?.evaluateJavaScript("window.dispatchEvent(new Event('friday:changed'))") }
        web.load(URLRequest(url: PagesHost.address(page)))
        return web
    }

    func updateUIView(_ web: WKWebView, context: Context) { (context.coordinator.drawn, context.coordinator.go) = (drawn, go) }

    static func dismantleUIView(_ web: WKWebView, coordinator: PagesHost) {
        coordinator.pages.closed()
        web.configuration.userContentController.removeAllScriptMessageHandlers()
    }
}

/// What a page reaches: the app's files, by an address of their own, and `pages`.
@MainActor
final class PagesHost: NSObject, WKURLSchemeHandler, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    static let scheme = "friday-pages"
    static func address(_ page: EyePage) -> URL { URL(string: "\(scheme)://app/phone.html#/\(page.rawValue)")! }

    let pages: Pages
    var drawn: () -> Void = {}
    var go: (String) -> Void = { _ in }
    init(pages: Pages) { self.pages = pages }

    private static let kinds = ["html": "text/html", "js": "text/javascript", "css": "text/css", "woff2": "font/woff2",
                                "svg": "image/svg+xml", "png": "image/png"]

    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let asked = task.request.url!
        let file = Bundle.main.resourceURL?.appendingPathComponent("Pages").appendingPathComponent(asked.path).standardizedFileURL
        guard let file, file.path.contains("/Pages/"), let kind = Self.kinds[file.pathExtension], let data = try? Data(contentsOf: file) else {
            return task.didFailWithError(URLError(.fileDoesNotExist))
        }
        task.didReceive(HTTPURLResponse(url: asked, statusCode: 200, httpVersion: nil,
                                        headerFields: ["Content-Type": kind, "Content-Length": "\(data.count)"])!)
        task.didReceive(data)
        task.didFinish()
    }

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) async -> (Any?, String?) {
        guard let said = message.body as? [String: Any] else { return (nil, nil) }
        if let path = said["ask"] as? String {
            return (Self.reply(await pages.look(path, keeping: said["kept"] as? Bool ?? true)), nil)
        }
        if let command = said["do"] as? String {
            return (Self.reply(await pages.change(command, said["input"] as? [String: Any] ?? [:])), nil)
        }
        if let link = said["go"] as? String { go(link) }
        if said["drawn"] != nil { drawn() }
        return (nil, nil)
    }

    private static func reply(_ answer: PageAnswer) -> [String: Any] { ["status": answer.status, "body": answer.body] }

    /// A link out of Friday opens in Safari; nothing else leaves the page.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async -> WKNavigationActionPolicy {
        guard let url = action.request.url, url.scheme != Self.scheme else { return .allow }
        if ["https", "http", "mailto"].contains(url.scheme) { await UIApplication.shared.open(url) }
        return .cancel
    }

    /// iOS ended the page to save memory: opened again, from what's kept.
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { webView.reload() }
}
