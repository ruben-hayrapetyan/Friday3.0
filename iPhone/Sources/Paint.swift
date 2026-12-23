import SwiftUI

/// Chroma's paints (Ink.pigments) as colors for the light page and the dark one.
enum Paint {
    static func color(_ shade: Shade) -> Color {
        let pair = Ink.paint(shade, accentHue: Look.worn.accentHue)
        return Look.paper(pair.light, pair.dark)
    }

    static func paper(_ light: UInt32, _ dark: UInt32) -> Color { Look.paper(light, dark) }

    static func color(_ id: String) -> Color { color(.pigment(id)) }

    /// A block filled with its paint (Solid blocks), and the words on it.
    static func solid(_ block: Snapshot.Block, in s: Snapshot) -> (fill: Color, words: Color) {
        let pair = Ink.paint(s.shade(of: block), accentHue: Look.worn.accentHue)
        let (day, night) = (Ink.solid(pair.light, light: true), Ink.solid(pair.dark, light: false))
        return (Look.paper(day.fill, night.fill), Look.paper(day.words, night.words))
    }

    static func of(_ block: Snapshot.Block, in s: Snapshot) -> Color { color(s.shade(of: block)) }

    static func of(_ todo: Snapshot.Todo, in s: Snapshot) -> Color { color(s.shade(area: todo.area, preset: todo.preset)) }
}
