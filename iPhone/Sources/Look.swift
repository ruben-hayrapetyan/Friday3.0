import CoreText
import SwiftUI
#if canImport(UIKit)
import UIKit
typealias PlatformColor = UIColor
typealias PlatformFont = UIFont
#else
import AppKit  // the Mac's widget wears the same look (21 Dec)
typealias PlatformColor = NSColor
typealias PlatformFont = NSFont
#endif

/// Friday's look, as the Mac's pages have it (web/src/theme/look.ts): paper and ink, a cool desk with pages on it,
/// color spent on content and never on chrome; an iron-gall navy ink for what you tap; one red kept for now and
/// overdue, a gold mark for what needs you. Three faces, one job each: serif headings (what you're looking at), sans
/// for what people wrote, mono for what Friday prints. Apple's own faces: New York, SF and SF Mono.
enum Look {
    static let desk = paper(0xeceee9, 0x0f1113)  // the page behind
    static let leaf = paper(0xfbfbf8, 0x1a1d20)  // a page on it: the day, a list's rows
    static let ink = paper(0x1a1d1c, 0xe8ebe7)
    /// The look worn: the phone's own (Phone.look; 29 Dec, the user: "the iphone visual customization should be seperate
    /// from the macs"), from what's shown, set as the app draws (RootView); in the Mac's widget, the Mac's. Friday's
    /// defaults until one says otherwise.
    static private(set) var worn = Snapshot.LookOut.standard
    /// Friday's ink, in the Mac's hue: its navy by default (oklch 0.34/0.76, 0.075, 255)
    static var accent: Color { paper(Ink.accentHex(worn.accentHue, light: true), Ink.accentHex(worn.accentHue, light: false)) }
    /// Wear `look` (none: the Mac's defaults); true, so a view can say `let _ = Look.wear(...)` as it draws.
    @discardableResult static func wear(_ look: Snapshot.LookOut?) -> Bool {
        let look = look ?? .standard
        if worn != look {
            worn = look
            #if canImport(UIKit)
            titles()  // the navigation bars made from here on head in its face
            #endif
        }
        return true
    }

    /// The Mac's heading faces, from the app's Resources/Fonts (Archivo and Inter, SIL OFL): once, at launch.
    static func registerFaces() {
        let urls = (Bundle.main.urls(forResourcesWithExtension: "ttf", subdirectory: nil) ?? [])
            + (Bundle.main.urls(forResourcesWithExtension: "ttf", subdirectory: "Fonts") ?? [])
        CTFontManagerRegisterFontURLs(urls as CFArray, .process, true, nil)
    }

    // Settings → Appearance → Floating panels on this phone (29 Dec): the Now bar and the cards that slide up
    private static let lifted = paper(0xe0e3de, 0x2c3134)  // one plain gray, off the page
    /// What a card that slides up is painted: the desk, as it was, under Glass; one plain gray; or a page, a line round it.
    static var card: Color {
        switch worn.panel {
        case .glass: desk
        case .flat: lifted
        case .outline: leaf
        }
    }
    /// What lies on such a card: a leaf, or on a card that's a leaf itself, the desk.
    static var onCard: Color { worn.panel == .outline ? desk : leaf }
    /// The same for a list's rows; under Glass, a list's own.
    static var rows: Color? { worn.panel == .glass ? nil : onCard }
    /// The thin line round an outlined one.
    static let line = ink.opacity(0.3)

    private static let weights: [(Font.Weight, Int)] = [(.ultraLight, 100), (.thin, 200), (.light, 300),
        (.regular, 400), (.medium, 500), (.semibold, 600), (.bold, 700), (.heavy, 800), (.black, 900)]
    private static func number(_ weight: Font.Weight) -> Int { weights.first { $0.0 == weight }?.1 ?? 600 }
    private static func weight(_ number: Int) -> Font.Weight { weights.first { $0.1 == number }?.0 ?? .semibold }

    private static func uiStyle(_ style: Font.TextStyle) -> PlatformFont.TextStyle {
        switch style {
        case .largeTitle: .largeTitle
        case .title: .title1
        case .title2: .title2
        case .title3: .title3
        case .headline: .headline
        case .subheadline: .subheadline
        case .callout: .callout
        case .footnote: .footnote
        case .caption: .caption1
        case .caption2: .caption2
        default: .body
        }
    }
    static let now = paper(0xc7332a, 0xee6a5e)  // the now line and what's overdue: lines, dots and fills
    /// Red words, a little darker on the light page, where the marks' red read at 3.7 to 1 on a red wash (24 Dec, the
    /// user's answer): the Mac's --fr-due (web/src/theme/look.ts DUE; paints.agreement.test.ts holds the two together).
    static let due = paper(0xa8281f, 0xee6a5e)
    static let mark = paper(0xb08423, 0xd8a94a)  // what needs you
    static let breakInk = paper(0x2c6a61, 0x86c7bd)  // a break's days (the Mac's --fr-break): a soft teal, never a status
    /// Words on the navy ink: paper white on the light page's navy, the night's ink on the dark page's pale navy
    /// (13 Dec, the review: white on the pale navy read at 2 to 1).
    static let onAccent = paper(0xffffff, 0x0f1113)
    /// The navy behind white words the system draws (a row's swipe buttons): deep enough for them in the dark too.
    static var deepAccent: Color { paper(Ink.accentHex(worn.accentHue, light: true), Ink.deepHex(worn.accentHue)) }

    /// The same for Done's, green.
    static let deepGreen = paper(Ink.deep(Ink.pigments["green"]!.light), Ink.deep(Ink.pigments["green"]!.light))

    /// What you're looking at: in the Mac's Heading face and weight (17 Dec), sized with the text style.
    static func head(_ style: Font.TextStyle, _ weight: Font.Weight = .semibold) -> Font {
        if let face = Ink.face(worn.headFont, worn.headWeight, number(weight)) {
            // the style's size at the usual text size: `relativeTo` grows it (23 Dec, the audit: grown already, it grew twice)
            #if canImport(UIKit)
            let usual = UIFont.preferredFont(forTextStyle: uiStyle(style), compatibleWith: UITraitCollection(preferredContentSizeCategory: .large))
            #else
            let usual = NSFont.preferredFont(forTextStyle: uiStyle(style))
            #endif
            return .custom(face, size: usual.pointSize, relativeTo: style)
        }
        return .system(style, design: .serif).weight(Self.weight(Ink.serifWeight(worn.headWeight, number(weight))))
    }

    static func printed(_ style: Font.TextStyle, _ weight: Font.Weight = .regular) -> Font {
        .system(style, design: .monospaced).weight(weight)
    }

    /// One color in the light and one in the dark, as the device (or Friday's Theme) is.
    static func paper(_ light: UInt32, _ dark: UInt32) -> Color {
        #if canImport(UIKit)
        Color(UIColor { trait in rgb(trait.userInterfaceStyle == .dark ? dark : light) })
        #else
        Color(NSColor(name: nil) { look in rgb(look.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light) })
        #endif
    }

    static func rgb(_ hex: UInt32) -> PlatformColor {
        let (r, g, b) = (CGFloat((hex >> 16) & 0xff) / 255, CGFloat((hex >> 8) & 0xff) / 255, CGFloat(hex & 0xff) / 255)
        #if canImport(UIKit)
        return UIColor(red: r, green: g, blue: b, alpha: 1)
        #else
        return NSColor(srgbRed: r, green: g, blue: b, alpha: 1)
        #endif
    }

    #if canImport(UIKit)
    /// Navigation titles in Friday's serif, as its pages head each place.
    static func titles() {
        UINavigationBar.appearance().titleTextAttributes = [.font: title(17, 600)]
    }
    /// A page's name beside its buttons (Screens.swift, pageTitle).
    static var pageName: Font { Font(title(31, 700)) }

    private static func title(_ size: CGFloat, _ weight: Int) -> UIFont {
        if let face = Ink.face(worn.headFont, worn.headWeight, weight), let font = UIFont(name: face, size: size) {
            return font  // the Mac's Heading face (17 Dec)
        }
        let w = Ink.serifWeight(worn.headWeight, weight)
        let base = UIFont.systemFont(ofSize: size, weight: w >= 800 ? .heavy : w >= 700 ? .bold : .semibold)
        return UIFont(descriptor: base.fontDescriptor.withDesign(.serif) ?? base.fontDescriptor, size: size)
    }
    #endif
}

/// Friday's mark: the ring of the Mac's icon (Mac/Shared/FridayIcon.swift), filling clockwise from twelve as the week
/// comes round to Friday and closed in gold all Friday, live, as the Mac's Dock icon (Mac/Shared/FridayCountdown.swift).
struct FridayRing: View {
    var size: CGFloat = 12
    var color: Color = Look.accent

    var body: some View {
        let week = FridayCountdown(at: Clock.now(), calendar: .current)
        let line = max(size * 0.2, 1.6)
        ZStack {
            Circle().stroke(color.opacity(0.22), lineWidth: line)
            Circle().trim(from: 0, to: week.ringLevel)
                .stroke(week.isFriday ? Look.mark : color, style: StrokeStyle(lineWidth: line, lineCap: .round))
                .rotationEffect(.degrees(-90))
        }
        .padding(line / 2)
        .frame(width: size, height: size)
        .accessibilityHidden(true)
    }
}

/// Paper behind a list: the desk, rows on leaves.
extension View {
    /// The one button you came for: filled in the navy ink, its words readable on it in light and dark.
    func prominent() -> some View { buttonStyle(.borderedProminent).foregroundStyle(Look.onAccent) }

    /// A list on Friday's desk, its top edge solid, so what scrolls under the search field or the bar is hidden
    /// there, not read through it (11 Dec: To-do's rows showed through "Search to-dos").
    #if canImport(UIKit)
    func onPaper(_ paper: Color = Look.desk) -> some View {
        scrollContentBackground(.hidden).background(paper).modifier(SolidEdge())
    }

    /// A list in a card that slides up: under Glass, on iOS's own paper.
    @ViewBuilder func inCard() -> some View { if Look.worn.panel == .glass { self } else { onPaper(Look.card) } }

    /// A card that slides up, painted as Floating panels has it. `usual`: what it's painted under Glass; none, iOS's own.
    func asCard(_ usual: Color? = nil) -> some View { modifier(SlidesUp(usual: usual)) }
    #endif

    /// Lit as Settings → Appearance → Glow has it: a soft light around it, in the dark only (29 Dec).
    func lit(_ what: Snapshot.LookOut.Lit, _ color: Color) -> some View {
        modifier(Glowing(on: Look.worn.lights(what), thin: what != .today, color: color))
    }
}

private struct Glowing: ViewModifier {
    @Environment(\.colorScheme) private var scheme
    let on: Bool
    let thin: Bool  // a line casts little light of its own: lit twice, as bright as drawn (UI/iphone-own-look)
    let color: Color

    func body(content: Content) -> some View {
        let light = on && scheme == .dark ? color : .clear
        content.shadow(color: thin ? light : light.opacity(0.9), radius: thin ? 3.5 : 7).shadow(color: thin ? light : .clear, radius: 4)
    }
}

#if canImport(UIKit)
/// The solid edge at a list's top, only while something is under it (30 Dec: iOS left it on in the Inbox with nothing
/// scrolled, a band behind the page's name).
private struct SolidEdge: ViewModifier {
    @State private var under = false

    func body(content: Content) -> some View {
        content.scrollEdgeEffectStyle(.hard, for: .top).scrollEdgeEffectHidden(!under, for: .top)
            .onScrollGeometryChange(for: Bool.self) { $0.contentOffset.y + $0.contentInsets.top > 1 } action: { under = $1 }
    }
}

private struct SlidesUp: ViewModifier {
    let usual: Color?

    func body(content: Content) -> some View {
        painted(content)
            .overlay {
                if Look.worn.panel == .outline {
                    // down the card's own edge, which cuts the outer half away
                    ConcentricRectangle(corners: .concentric, isUniform: false).stroke(Look.line, lineWidth: 2)
                        .ignoresSafeArea().allowsHitTesting(false).accessibilityHidden(true)
                }
            }
    }

    // One with a paint of its own keeps to one branch: Settings, where this is chosen, would close as it changed
    @ViewBuilder private func painted(_ content: Content) -> some View {
        if usual == nil && Look.worn.panel == .glass { content } else { content.presentationBackground(Look.card) }
    }
}
#endif

/// A press said the moment it lands (17 Dec, the owner: "you know how the shading instantaneously shifts for a little to
/// indicate a click"): in a scrolling page iOS holds a button's pressed look back on a quick tap, so a plain button
/// showed nothing until its answer did. This one dims while pressed, holds that a beat after a quick tap, and ticks.
struct Pressable: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View { Pressed(configuration: configuration) }

    private struct Pressed: View {
        let configuration: ButtonStyleConfiguration
        @State private var held = false

        var body: some View {
            let down = configuration.isPressed || held
            configuration.label
                .opacity(down ? 0.55 : 1)
                .scaleEffect(down ? 0.97 : 1)
                .animation(.easeOut(duration: 0.1), value: down)
                .onChange(of: configuration.isPressed) { _, pressed in
                    guard !pressed else { return }
                    held = true
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { held = false }
                }
                .sensoryFeedback(.impact(weight: .light), trigger: configuration.isPressed) { _, now in now }
        }
    }
}

extension View {
    /// A bordered or filled button's press, said at once: a quick dip and a tick as the tap lands (Pressable's, for
    /// iOS's own styles, which a style of Friday's can't wrap).
    func tapFeedback() -> some View { modifier(TapFeedback()) }
}

private struct TapFeedback: ViewModifier {
    @State private var taps = 0
    @State private var dip = false

    func body(content: Content) -> some View {
        content
            .opacity(dip ? 0.55 : 1)
            .scaleEffect(dip ? 0.97 : 1)
            .simultaneousGesture(TapGesture().onEnded {
                taps += 1
                withAnimation(.easeOut(duration: 0.06)) { dip = true }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.16) { withAnimation(.easeOut(duration: 0.18)) { dip = false } }
            })
            .sensoryFeedback(.impact(weight: .light), trigger: taps)
    }
}

