import Foundation

/// Coada pe disc: câte un eveniment pe linie, adăugat înainte de orice încercare de trimitere.
/// Rămâne întreagă și dacă sistemul oprește aplicația în timpul scrierii sau discul refuză o scriere:
/// o linie începută se ignoră, iar următorul eveniment începe pe linia lui.
public actor FileEventStore: EventStore {
    private let url: URL
    private var events: [QueuedEvent]?

    public init(url: URL) {
        self.url = url
    }

    public func append(_ event: QueuedEvent) throws {
        var events = try load()
        guard !events.contains(where: { $0.id == event.id }) else { return }
        var line = try Self.encoder.encode(event)
        line.append(Self.newline)
        if let file = try? FileHandle(forUpdating: url) {
            defer { try? file.close() }
            let end = try file.seekToEnd()
            // O linie ruptă de o scriere eșuată se închide întâi, altfel evenimentul nou s-ar lipi de ea
            // și s-ar pierde la următoarea pornire.
            if end > 0 {
                try file.seek(toOffset: end - 1)
                if try file.read(upToCount: 1) != Data([Self.newline]) { line.insert(Self.newline, at: 0) }
            }
            do {
                try file.write(contentsOf: line)
            } catch {
                // Ce a apucat să se scrie se taie la loc; evenimentul nu a intrat în coadă și se reîncearcă.
                try? file.truncate(atOffset: end)
                throw error
            }
        } else {
            try write(line)
        }
        events.append(event)
        self.events = events
    }

    public func pending(limit: Int) throws -> [QueuedEvent] {
        Array(try load().sorted { $0.recordedAt < $1.recordedAt }.prefix(max(0, limit)))
    }

    public func acknowledge(_ ids: Set<QueuedEvent.ID>) throws {
        let remaining = try load().filter { !ids.contains($0.id) }
        var content = Data()
        for event in remaining {
            content.append(try Self.encoder.encode(event))
            content.append(Self.newline)
        }
        try write(content)
        events = remaining
    }

    private func load() throws -> [QueuedEvent] {
        if let events { return events }
        guard FileManager.default.fileExists(atPath: url.path) else {
            events = []
            return []
        }
        // O eroare de citire, ca la un telefon încă nedeblocat după pornire, nu înseamnă o coadă goală.
        let data = try Data(contentsOf: url)
        let loaded = data.split(separator: Self.newline).compactMap {
            try? Self.decoder.decode(QueuedEvent.self, from: Data($0))
        }
        // O linie neterminată la sfârșit s-ar lipi de următorul eveniment.
        if let last = data.last, last != Self.newline {
            var content = Data()
            for event in loaded {
                content.append(try Self.encoder.encode(event))
                content.append(Self.newline)
            }
            try write(content)
        }
        events = loaded
        return loaded
    }

    private func write(_ data: Data) throws {
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        #if os(iOS)
        // Aplicația scrie și cu telefonul blocat în buzunar.
        try data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
        #else
        try data.write(to: url, options: .atomic)
        #endif
    }

    private static let newline = UInt8(ascii: "\n")
    private static let encoder = JSONEncoder()
    private static let decoder = JSONDecoder()
}
