import Foundation

/// Catalogul din aplicație (`Resources/festivals.json`): cum se prezintă un festival și ce bilete are.
/// Contractul nu are încă prețuri și nici imagini, deci și serviciul real ia prezentarea de aici.
struct FestivalCatalog: Sendable {
    struct Entry: Sendable {
        let eventID: FestivalEvent.ID
        /// Fișierul de program din aplicație, pentru serviciul demo.
        let lineUp: String
        /// Codul biletului demo al festivalului, pentru serviciul demo.
        let ticketCode: String
        let isFictional: Bool
        let presentation: Presentation
    }

    struct Presentation: Sendable {
        let tagline: String
        let artwork: String
        let headliners: [String]
        let offers: [TicketOffer]
    }

    let entries: [Entry]
    /// Pentru un eveniment de la server pe care catalogul nu îl cunoaște.
    let fallback: Presentation

    /// Fișierul vine cu aplicația și este citit și în teste, deci o eroare aici e una de build.
    static let bundled: FestivalCatalog = {
        let file: CatalogFile = BundledResource.decode("festivals", "json")
        return FestivalCatalog(
            entries: file.festivals.map {
                Entry(
                    eventID: $0.eventId,
                    lineUp: $0.lineUp,
                    ticketCode: $0.ticketCode,
                    isFictional: $0.fictional ?? false,
                    presentation: $0.presentation
                )
            },
            fallback: file.fallback.presentation
        )
    }()

    func presentation(for eventID: FestivalEvent.ID) -> Presentation {
        entries.first { $0.eventID == eventID }?.presentation ?? fallback
    }
}

/// Fișierele JSON puse în aplicație la build.
enum BundledResource {
    static func decode<File: Decodable>(_ name: String, _ ext: String) -> File {
        guard let url = Bundle.main.url(forResource: name, withExtension: ext) else {
            fatalError("Lipsește \(name).\(ext) din aplicație")
        }
        do {
            let decoder = JSONDecoder()
            decoder.keyDecodingStrategy = .convertFromSnakeCase
            return try decoder.decode(File.self, from: Data(contentsOf: url))
        } catch {
            fatalError("\(name).\(ext) nu se poate citi: \(error)")
        }
    }
}

private struct CatalogFile: Decodable {
    struct Offer: Decodable {
        let id: String
        let name: String
        let detail: String
        let priceLei: Int
    }

    struct Fallback: Decodable {
        let tagline: String
        let artwork: String
        let headliners: [String]
        let offers: [Offer]

        var presentation: FestivalCatalog.Presentation {
            .init(tagline: tagline, artwork: artwork, headliners: headliners, offers: offers.map(\.offer))
        }
    }

    struct Festival: Decodable {
        let eventId: String
        let lineUp: String
        let ticketCode: String
        let fictional: Bool?
        let tagline: String
        let artwork: String
        let headliners: [String]
        let offers: [Offer]

        var presentation: FestivalCatalog.Presentation {
            .init(tagline: tagline, artwork: artwork, headliners: headliners, offers: offers.map(\.offer))
        }
    }

    let fallback: Fallback
    let festivals: [Festival]
}

extension CatalogFile.Offer {
    fileprivate var offer: TicketOffer { .init(id: id, name: name, detail: detail, priceLei: priceLei) }
}
