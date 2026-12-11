import SwiftUI

/// Chroma's paints, as the Mac's pages mix them (web/src/lib/pigments.ts): each named after a real paint, a lighter
/// mix on the dark page. Red is kept for now and overdue.
enum Paint {
    static let pigments: [String: (light: UInt32, dark: UInt32)] = [
        "red": (0xc2402d, 0xe0715f), "orange": (0xd07758, 0xec9c7c), "yellow": (0xbe9a1f, 0xd9b84f),
        "sapgreen": (0x52a85b, 0x80d27f), "green": (0x34877a, 0x5fb3a5), "blue": (0x2a6c9c, 0x5f9ccb),
        "purple": (0x4a48a0, 0x8381d6), "violet": (0x8a4cb5, 0xb689d8), "pink": (0xa63f76, 0xd27aa8),
        "graphite": (0x6e7a8c, 0x9aa5b5), "manganese": (0x17a7d2, 0x19c4ec),
    ]

    static func color(_ shade: Shade) -> Color {
        switch shade {
        case .pigment(let id): return color(id)
        case .ink: return Look.accent
        case .hue, .neutral: return paper(shade.hex(dark: false) ?? 0, shade.hex(dark: true) ?? 0)
        }
    }

    static func paper(_ light: UInt32, _ dark: UInt32) -> Color {
        Color(UIColor { trait in
            let hex = trait.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255,
                           blue: CGFloat(hex & 0xff) / 255, alpha: 1)
        })
    }

    static func color(_ id: String) -> Color {
        let pair = pigments[id] ?? pigments["graphite"]!
        return Color(UIColor { trait in
            let hex = trait.userInterfaceStyle == .dark ? pair.dark : pair.light
            return UIColor(red: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255,
                           blue: CGFloat(hex & 0xff) / 255, alpha: 1)
        })
    }

    static func of(_ block: Snapshot.Block, in s: Snapshot) -> Color { color(s.shade(of: block)) }

    static func of(_ todo: Snapshot.Todo, in s: Snapshot) -> Color { color(s.shade(area: todo.area, preset: todo.preset)) }
}
