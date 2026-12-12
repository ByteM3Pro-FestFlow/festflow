import Foundation
import Testing

/// Ecranele iau culorile, mărimile, razele și distanțele din temă (`ios/FestFlow/Design/`), nu și le scriu singure.
/// Testul citește sursele ecranelor și pică la prima valoare scrisă direct, cu fișierul, linia și ce se folosește în loc.
struct ThemeUsageTests {
    /// Ce nu are voie să apară într-un ecran și ce se pune în loc.
    private static let rules: [(name: String, pattern: String, instead: String)] = [
        (
            "culoare scrisă direct",
            #"Color\((red|hex|white|hue|\.sRGB)|UIColor\(|#colorLiteral|Color\.(red|blue|green|black|white|gray|pink|purple|orange|yellow)\b|[(:?] ?\.(white|black|red|blue|gray)\b(?!\))"#
                + #"|\((\.white|\.black|\.red|\.blue|\.gray)\)"#,
            "o culoare din `Theme` (de exemplu `Theme.text`, `Theme.brand`)"
        ),
        (
            "mărime de literă scrisă direct",
            #"\.font\(\.system\(size:"#,
            "un rol de text: `.textRole(.body)` sau `Theme.TextRole.label.font`"
        ),
        (
            "literă de afiș cu număr",
            #"\.poster\(\s*[0-9]"#,
            "un rol de afiș: `.poster(.title)`"
        ),
        (
            "rază scrisă direct",
            #"cornerRadius:\s*[0-9]"#,
            "o rază din `Theme.Radius`"
        ),
        (
            "distanță scrisă direct",
            #"padding\((\.[a-zA-Z]+,\s*)?-?[0-9]"#,
            "o distanță din `Theme.Space` sau `screenGutter()`"
        ),
    ]

    /// Fișierele lăsate deoparte, fiecare cu motivul ei. Lista rămâne scurtă: un fișier iese din ea când e adus la temă.
    private static let exceptions: [String: String] = [
        "Features/Recap/RecapPages.swift":
            "Cadrele poveștii sunt compoziții de afiș: mărimile literelor și marginile lor fac parte din desen. Trec pe `Theme.PosterRole` în #185.",
        "Features/Recap/RecapPoster.swift":
            "Afișul trimis e o imagine de 360 × 640 cu mărimi fixe, nu un ecran care crește cu textul. Trece pe `Theme.PosterRole` în #185.",
    ]

    private static let scanned = ["Features", "Location"]

    /// `ios/FestFlow`, pornind de la acest fișier din `ios/FestFlowTests`.
    private static var sources: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("FestFlow")
    }

    private static func screenFiles() throws -> [(path: String, text: String)] {
        var files: [(String, String)] = []
        for folder in scanned {
            let root = sources.appendingPathComponent(folder)
            let found = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)?.allObjects as? [URL] ?? []
            for url in found where url.pathExtension == "swift" {
                let path = folder + url.path.dropFirst(root.path.count)
                files.append((path, try String(contentsOf: url, encoding: .utf8)))
            }
        }
        return files.sorted { $0.0 < $1.0 }
    }

    @Test func screensTakeTheirValuesFromTheTheme() throws {
        let files = try Self.screenFiles()
        // Dacă drumul spre surse se strică, testul ar trece fără să fi citit nimic.
        #expect(files.count > 10, "Sursele ecranelor nu au fost găsite în \(Self.sources.path)")
        let rules = try Self.rules.map { (rule: $0, regex: try NSRegularExpression(pattern: $0.pattern)) }
        for file in files where Self.exceptions[file.path] == nil {
            for (index, line) in file.text.components(separatedBy: "\n").enumerated() {
                // Comentariile pot numi ce nu e voie, ca să explice.
                let code = line.components(separatedBy: "//").first ?? line
                for (rule, regex) in rules {
                    let found = regex.firstMatch(in: code, range: NSRange(code.startIndex..., in: code)) != nil
                    #expect(
                        !found,
                        "ios/FestFlow/\(file.path):\(index + 1): \(rule.name). Folosește \(rule.instead). Linia: \(line.trimmingCharacters(in: .whitespaces))"
                    )
                }
            }
        }
    }

    @Test func everyExceptionStillExists() throws {
        let paths = Set(try Self.screenFiles().map(\.path))
        for (path, reason) in Self.exceptions {
            #expect(paths.contains(path), "Excepția \(path) nu mai există; scoate-o din listă. Motivul ei era: \(reason)")
        }
    }
}
