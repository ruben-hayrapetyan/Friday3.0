import Foundation

/// Friday's inks as numbers, the Mac's way (web/src/theme/look.ts): OKLCH to sRGB, the accent's ink from its hue, and
/// how far apart two colors read. Kept apart from the views, so the logic tests check them (17 Dec: the phone wears
/// the Mac's look).
enum Ink {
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
