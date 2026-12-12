import CoreLocation
import Foundation
import LocationCore
import SwiftUI
import Testing
@testable import FestFlow

@MainActor
struct SampleDataTests {
    private let service = SampleFestivalService(now: Date(timeIntervalSince1970: 1_797_069_600)) // 12 dec. 2026, 12:00

    @Test func performancesDoNotOverlapAndIDsAreUnique() async throws {
        let event = try await service.event(id: "demo-festival")
        #expect(event.artists.count == 15)
        for night in event.nights {
            for (current, next) in zip(night.performances, night.performances.dropFirst()) {
                #expect(current.start < current.end)
                #expect(current.end <= next.start)
            }
        }
        #expect(event.nights[0].performances[0].start.clockText == "18:30")
        #expect(event.nights[1].date.longDayText == "Sâmbătă, 12 decembrie")
    }

    @Test func clockTimesSurviveTheAutumnTimeChange() async throws {
        // 26 oct. 2026: seara precedentă este cea în care ora se dă înapoi.
        let service = SampleFestivalService(now: Date(timeIntervalSince1970: 1_793_008_800))
        let night = try #require(try await service.event(id: "demo-festival").nights.first)
        #expect(night.date.longDayText == "Duminică, 25 octombrie")
        #expect(night.performances.map(\.start.clockText) == ["18:30", "19:40", "21:00", "22:20", "23:50"])
    }

    @Test func zonesDoNotOverlapAndAreWideEnoughForGPS() async throws {
        let zones = try await service.venueZones().map(\.zone)
        #expect(zones.count == 9)
        for zone in zones {
            let center = try #require(zone.polygon.labelPoint)
            #expect(zones.filter { $0.polygon.contains(center) } == [zone])
            let corners = zone.polygon.vertices
            #expect(corners[0].distance(to: corners[1]) >= 40)
            #expect(corners[1].distance(to: corners[2]) >= 40)
        }
    }

    @Test func statisticsAddUpAcrossDays() async throws {
        let statistics = try await service.statistics()
        let zoneIDs = Set(try await service.venueZones().map(\.id))
        let total = statistics.timePerZone()
        #expect(total.allSatisfy { zoneIDs.contains($0.zoneID) })
        #expect(total.first?.zoneID == "arena")
        #expect(total.first?.duration == TimeInterval(238 * 60))
        let perDay = statistics.days.flatMap { statistics.timePerZone(dayID: $0.id) }
        let zoneSum = total.reduce(0) { $0 + $1.duration }
        #expect(perDay.reduce(0) { $0 + $1.duration } == zoneSum)
        #expect(statistics.timeInVenue() == statistics.days.reduce(0) { $0 + $1.timeInVenue })
        for day in statistics.days {
            #expect(statistics.timeInVenue(dayID: day.id) >= day.zones.reduce(0) { $0 + $1.duration })
        }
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
