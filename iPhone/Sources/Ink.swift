import Foundation

/// Friday's inks as numbers, the Mac's way (web/src/theme/look.ts): OKLCH to sRGB, the accent's ink from its hue, and
/// how far apart two colors read. Kept apart from the views, so the logic tests check them (17 Dec: the phone wears
/// the Mac's look).
enum Ink {
    /// Chroma's paints, as the Mac's pages mix them (web/src/lib/pigments.ts): each named after a real paint, a lighter
    /// mix on the dark page. Red is kept for now and overdue.
    static let pigments: [String: (light: UInt32, dark: UInt32)] = [
        "red": (0xc2402d, 0xe0715f), "orange": (0xd07758, 0xec9c7c), "yellow": (0xbe9a1f, 0xd9b84f),
        "sapgreen": (0x52a85b, 0x80d27f), "green": (0x34877a, 0x5fb3a5), "blue": (0x2a6c9c, 0x5f9ccb),
        "purple": (0x4a48a0, 0x8381d6), "violet": (0x8a4cb5, 0xb689d8), "pink": (0xa63f76, 0xd27aa8),
        "graphite": (0x6e7a8c, 0x9aa5b5), "manganese": (0x17a7d2, 0x19c4ec),
    ]

    /// A shade's color on the light page and on the dark one.
    static func paint(_ shade: Shade, accentHue: Int) -> (light: UInt32, dark: UInt32) {
        switch shade {
        case .pigment(let id): return pigments[id] ?? pigments["graphite"]!
        case .ink: return (accentHex(accentHue, light: true), accentHex(accentHue, light: false))
        case .hue, .neutral: return (shade.hex(dark: false) ?? 0, shade.hex(dark: true) ?? 0)
        }
    }

    /// A block filled with its paint, and its words in whichever of paper and ink reads on it (4.5 to 1); on paper, a
    /// paint neither reads on is a little deeper. As the Mac's Solid blocks (web/src/theme/skin.ts `solid`).
    static func solid(_ paint: UInt32, light: Bool) -> (fill: UInt32, words: UInt32) {
        let (paper, ink, night) = (0xfbfbf8, 0x1a1d1c, 0x0f1113) as (UInt32, UInt32, UInt32)
        if !light { return (paint, night) }  // the dark page's paints are all light enough for its own dark
        if contrast(paper, paint) >= reads { return (paint, paper) }
        if contrast(ink, paint) >= reads { return (paint, ink) }
        let deeper = [92, 84, 76, 68].map { mix(paint, ink, $0) }.first { contrast(paper, $0) >= reads }
        return (deeper ?? mix(paint, ink, 60), paper)
    }

    static let reads = 4.5  // to 1, as every word

    /// `share` (0–100) of `a` over `b`, as CSS's color-mix(in srgb, …) does.
    static func mix(_ a: UInt32, _ b: UInt32, _ share: Int) -> UInt32 {
        [16, 8, 0].reduce(UInt32(0)) { hex, shift in
            let (x, y) = (Double(a >> shift & 0xff), Double(b >> shift & 0xff))
            return hex << 8 | UInt32((x * Double(share) / 100 + y * (1 - Double(share) / 100)).rounded())
        }
    }

    /// OKLCH to sRGB, clipped: 0xRRGGBB, as look.ts's oklch().
    static func oklch(_ L: Double, _ C: Double, _ h: Double) -> UInt32 {
        let a = C * cos(h * .pi / 180), b = C * sin(h * .pi / 180)
        let l = pow(L + 0.3963377774 * a + 0.2158037573 * b, 3)
        let m = pow(L - 0.1055613458 * a - 0.0638541728 * b, 3)
        let s = pow(L - 0.0894841775 * a - 1.291485548 * b, 3)
        let rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                   -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                   -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s]
        return rgb.reduce(UInt32(0)) { hex, x in
            let c = max(0, min(1, x))
            let g = c <= 0.0031308 ? 12.92 * c : 1.055 * pow(c, 1 / 2.4) - 0.055
            return hex << 8 | UInt32((g * 255).rounded())
        }
    }

    /// The ink of a hue: dark and quiet on paper, light on the dark page (accentHex).
    static func accentHex(_ hue: Int, light: Bool) -> UInt32 {
        light ? oklch(0.34, 0.075, Double(hue)) : oklch(0.76, 0.075, Double(hue))
    }

    /// The ink deep enough for white words in the dark (a row's swipe buttons; 13 Dec, the review).
    static func deepHex(_ hue: Int) -> UInt32 { oklch(0.44, 0.1, Double(hue)) }

    /// A paint deep enough for white words on it (Done's swipe; 24 Dec, the audit: white on the dark page's pale teal read at
    /// 2.5 to 1).
    static func deep(_ paint: UInt32) -> UInt32 {
        [100, 92, 84, 76, 68].map { mix(paint, 0, $0) }.first { contrast(0xffffff, $0) >= reads } ?? mix(paint, 0, 60)
    }

    /// The theme as the phone's: dark, light, or the phone's own (nil).
    static func dark(_ theme: String) -> Bool? { theme == "Dark" ? true : theme == "Light" ? false : nil }

    /// The face a heading drawn at `weight` (100–900) wears, by its name in Resources/Fonts: the Mac's Heading face and
    /// weight as look.ts weighs them (Archivo 700, Black 900; Inter 700, Black 800); nil for the serif, the system's
    /// own (New York). A heading drawn semibold is the heading weight; lighter words stay lighter, bolder go heavier.
    static func face(_ font: String, _ headWeight: String, _ weight: Int) -> String? {
        let faces: [Int: String]
        let heading: Int
        switch font {
        case "Archivo":
            faces = [400: "ArchivoSemiBold-Regular", 600: "ArchivoSemiBold-SemiBold", 700: "ArchivoSemiBold-Bold",
                     800: "ArchivoSemiBold-ExtraBold", 900: "ArchivoSemiBold-Black"]
            heading = headWeight == "Black" ? 900 : 700
        case "Inter":
            faces = [400: "Inter-Regular", 600: "Inter-SemiBold", 700: "Inter-Bold", 800: "Inter-ExtraBold"]
            heading = headWeight == "Black" ? 800 : 700
        default:
            return nil
        }
        let wanted = weight <= 400 ? 400 : weight < 600 ? 600 : weight == 600 ? heading : max(heading, 800)
        return faces[faces.keys.filter { $0 <= wanted }.max() ?? 400]
    }

    /// The serif's weight for a heading drawn at `weight`: as drawn in Bold, a step heavier in Black (600 to 700).
    static func serifWeight(_ headWeight: String, _ weight: Int) -> Int {
        headWeight == "Black" ? min(900, weight + 100) : weight
    }

    /// WCAG's contrast between two colors, 1 to 21.
    static func contrast(_ a: UInt32, _ b: UInt32) -> Double {
        func luminance(_ hex: UInt32) -> Double {
            let parts = [hex >> 16 & 0xff, hex >> 8 & 0xff, hex & 0xff].map { Double($0) / 255 }
            let lin = parts.map { $0 <= 0.04045 ? $0 / 12.92 : pow(($0 + 0.055) / 1.055, 2.4) }
            return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
        }
        let (x, y) = (luminance(a), luminance(b))
        return (max(x, y) + 0.05) / (min(x, y) + 0.05)
    }
}
