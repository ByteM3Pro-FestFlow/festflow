import CoreLocation
import Foundation
import LocationCore
import SwiftUI
import Testing
@testable import FestFlow

@MainActor
struct SampleDataTests {
    private let service = SampleFestivalService()

    @Test func lineUpMatchesTheAnnouncedProgram() async throws {
        let event = try await service.currentEvent()
        #expect(event.nights.map(\.id) == ["2025-07-10", "2025-07-11", "2025-07-12", "2025-07-13"])
        #expect(event.nights.map(\.performances.count) == [10, 11, 12, 11])

        // Tabelul din docs/02, seara rulată în demo.
        let saturday = event.nights[2]
        #expect(saturday.date.longDayText == "Sâmbătă, 12 iulie")
        #expect(saturday.performances.map { "\($0.start.clockText) \($0.artist.name)" } == [
            "18:00 Badd G", "18:30 Candyboii", "19:05 Killa Fonic", "20:10 Oscar", "21:10 NAV", "22:25 Lil Tecca",
            "00:00 A$AP Rocky", "01:30 Lil Baby", "02:45 Albert NBN", "03:20 NLE Choppa", "04:05 Lil Pump", "05:00 IAN",
        ])
        // Id-ul din exemplele contractului.
        #expect(saturday.performances[6].artist.id == "asap-rocky")
    }

    @Test func performancesAreInOrderWithUniqueArtists() async throws {
        let event = try await service.currentEvent()
        let sets = event.nights.flatMap(\.performances)
        #expect(Set(sets.map(\.id)).count == sets.count)
        #expect(event.artists.count == Set(sets.map(\.artist.name)).count)
        for night in event.nights {
            for set in night.performances { #expect(set.start < set.end) }
            for (current, next) in zip(night.performances, night.performances.dropFirst()) {
                #expect(current.end <= next.start)
            }
        }
    }

    @Test func zonesAreInsideThePerimeterAndDoNotOverlap() async throws {
        let layout = try await service.venueLayout()
        let zones = layout.zones.map(\.zone)
        let perimeter = try #require(layout.perimeter)
        #expect(zones.count == 9)
        for zone in zones {
            let center = try #require(zone.polygon.labelPoint)
            #expect(perimeter.contains(center))
            #expect(zones.filter { $0.polygon.contains(center) } == [zone])
        }
    }

    @Test func mapDetailsMatchTheSharedMap() async throws {
        let details = VenueDetails.demo
        #expect(details.alleys.count == 33)
        #expect(details.gates.map(\.id) == ["poarta-vest", "poarta-est", "poarta-arena"])
        #expect(details.points.count == 177)

        // Fiecare zonă și fiecare poartă are cifra ei, altfel harta ar avea locuri gri.
        let activity = try await service.venueActivity()
        let zoneIDs = try await service.venueLayout().zones.map(\.id)
        #expect(Set(activity.loads.keys) == Set(zoneIDs))
        #expect(Set(activity.entries.keys) == Set(details.gates.map(\.id)))
    }

    @Test func visitsAreConsistent() async throws {
        let statistics = try await service.statistics()
        let zoneIDs = Set(try await service.venueLayout().zones.map(\.id))
        let nightIDs = try await service.currentEvent().nights.map(\.id)
        #expect(statistics.days.map(\.id) == nightIDs)
        for day in statistics.days {
            let stay = try #require(day.stay)
            var previous = stay.arrival
            for visit in day.visits {
                #expect(zoneIDs.contains(visit.zoneID))
                #expect(visit.start >= previous)
                #expect(visit.end > visit.start)
                previous = visit.end
            }
            #expect(previous <= stay.departure)
            #expect(statistics.timePerZone(dayID: day.id).reduce(0) { $0 + $1.duration } <= day.timeInVenue)
        }
        #expect(statistics.timeInVenue() == 1831 * 60)
    }

    @Test func durationsReadNaturally() {
        #expect(TimeInterval(38 * 60).durationText == "38 min")
        #expect(TimeInterval(142 * 60).durationText == "2 h 22 min")
        #expect(TimeInterval(59.6 * 60).durationText == "1 h 0 min")
    }
}

@MainActor
struct LocationAccessTests {
    @Test func secondStepIsOfferedOnce() {
        #expect(LocationAccess(status: .authorizedWhenInUse, hasAskedForAlways: false) == .whileUsing(canAskForAlways: true))
        #expect(LocationAccess(status: .authorizedWhenInUse, hasAskedForAlways: true) == .whileUsing(canAskForAlways: false))
    }

    @Test func refusalNeverShowsPosition() {
        for status in [CLAuthorizationStatus.denied, .restricted, .notDetermined] {
            #expect(!LocationAccess(status: status, hasAskedForAlways: false).showsPosition)
        }
        #expect(LocationAccess(status: .authorizedAlways, hasAskedForAlways: true).showsPosition)
    }
}

struct ThemeTests {
    /// SwiftUI rezolvă culorile și în afara firului principal; o culoare legată de MainActor ar opri aplicația.
    @Test func coloursResolveOffTheMainThread() async {
        await Task.detached {
            for style in [UIUserInterfaceStyle.light, .dark] {
                let traits = UITraitCollection(userInterfaceStyle: style)
                _ = UIColor(Theme.ticketed).resolvedColor(with: traits)
            }
        }.value
    }
}
