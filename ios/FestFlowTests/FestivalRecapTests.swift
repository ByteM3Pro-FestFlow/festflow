import Foundation
import LocationCore
import Testing
@testable import FestFlow

@MainActor
struct FestivalRecapTests {
    private static let midnight = Calendar.festival.date(from: DateComponents(year: 2025, month: 7, day: 12))!

    private static func at(_ hour: Double) -> Date { midnight.addingTimeInterval(hour * 3600) }

    private static func zone(_ id: String, _ kind: VenueZone.Kind) -> VenueZone {
        VenueZone(zone: Zone(id: id, name: id, polygon: GeoPolygon(vertices: [])), kind: kind, requiresTicket: false)
    }

    private static func set(_ artist: String, _ start: Double, _ end: Double) -> Performance {
        Performance(
            id: "\(artist)-\(start)", artist: Artist(id: artist, name: artist), stage: "S", stageZoneID: "scena",
            start: at(start), end: at(end)
        )
    }

    private static func recap(
        _ visits: [(String, Double, Double)], sets: [Performance] = [], favourites: [String] = [],
        arrival: Double = 18, departure: Double = 30
    ) -> FestivalRecap? {
        FestivalRecap(
            event: FestivalEvent(
                id: "e", name: "E", venue: "V", nights: [FestivalNight(id: "n", date: midnight, performances: sets)]
            ),
            zones: [zone("scena", .stage), zone("bar", .bar)],
            statistics: VisitorStatistics(days: [.init(
                id: "n", date: midnight, stay: .init(arrival: at(arrival), departure: at(departure)),
                visits: visits.map { .init(zoneID: $0.0, start: at($0.1), end: at($0.2)) }
            )], asOf: at(48)),
            favourites: favourites.map { Artist(id: $0, name: $0) }
        )
    }

    @Test func artistTimeIsOnlyTheOverlapAtTheStage() throws {
        // La scenă 20–21 și 21:30–22, la bar între ele.
        let recap = try #require(Self.recap(
            [("scena", 20, 21), ("bar", 21, 21.5), ("scena", 21.5, 22)],
            sets: [Self.set("a", 19, 20.5), Self.set("b", 20.5, 23), Self.set("c", 23, 24)],
            favourites: ["c", "b"]
        ))
        #expect(recap.artists.map(\.artist.id) == ["b", "a"])
        #expect(recap.artists.map(\.duration) == [TimeInterval(3600), TimeInterval(1800)])
        #expect(recap.favouritesSeen.map(\.id) == ["b"])
    }

    @Test func passingByDoesNotCountAsSeen() throws {
        let sets = [Self.set("a", 20, 21)]
        let nine = try #require(Self.recap([("scena", 20, 20 + 9.0 / 60)], sets: sets))
        #expect(nine.artists.isEmpty)
        let eleven = try #require(Self.recap([("scena", 20, 20 + 11.0 / 60)], sets: sets))
        #expect(eleven.artists.count == 1)
    }

    @Test func midnightSplitsTheNight() throws {
        let late = try #require(Self.recap([("bar", 23, 25)], arrival: 22, departure: 26))
        #expect(late.timeAfterMidnight == TimeInterval(2 * 3600))
        #expect(late.afterMidnightPercent == 50)
        #expect(late.profile == .nightOwl)
        let early = try #require(Self.recap([("bar", 19, 20)], arrival: 18, departure: 21))
        #expect(early.timeAfterMidnight == 0)
        #expect(!RecapPage.pages(for: early).contains(.night))
    }

    @Test func profileFollowsTheStage() throws {
        #expect(try #require(Self.recap([("scena", 19, 22), ("bar", 22, 23)], departure: 23)).profile == .stage)
        #expect(try #require(Self.recap([("scena", 19, 20), ("bar", 20, 23)], departure: 23)).profile == .balanced)
    }

    @Test func placesAddUpToTheTimeInVenue() async throws {
        let service = SampleFestivalService()
        let recap = try #require(FestivalRecap(
            event: try await service.currentEvent(), zones: try await service.venueLayout().zones,
            statistics: try await service.statistics(), favourites: []
        ))
        #expect(recap.zones.reduce(recap.promenadeTime) { $0 + $1.duration } == recap.timeInVenue)
        #expect(recap.artists.count == 18)
        #expect(recap.stagePercent == 69)
        #expect(recap.afterMidnightPercent == 50)
    }

    @Test func upcomingFavouritesAreNotJudged() throws {
        let sets = [Self.set("a", 20, 21), Self.set("b", 23, 24)]
        let event = FestivalEvent(
            id: "e", name: "E", venue: "V", nights: [FestivalNight(id: "n", date: Self.midnight, performances: sets)]
        )
        let recap = try #require(FestivalRecap(
            event: event, zones: [],
            statistics: VisitorStatistics(days: [.init(
                id: "n", date: Self.midnight, stay: .init(arrival: Self.at(19), departure: Self.at(22)), visits: []
            )], asOf: Self.at(22)),
            favourites: sets.map(\.artist)
        ))
        #expect(recap.favourites.map(\.id) == ["a"])
    }

    /// Serverul dă doar totaluri: fără artiști prinși și fără ora plecării, dar timpul și zonele rămân.
    @Test func serverTotalsSkipThePagesTheyCannotTell() throws {
        let recap = try #require(FestivalRecap(
            event: FestivalEvent(id: "e", name: "E", venue: "V", nights: []),
            zones: [Self.zone("scena", .stage), Self.zone("bar", .bar)],
            statistics: VisitorStatistics(days: [.init(
                id: "n", date: Self.midnight, timeInVenue: 7200,
                zones: [.init(zoneID: "scena", duration: 5400), .init(zoneID: "bar", duration: 600)]
            )], asOf: Self.at(30)),
            favourites: []
        ))
        #expect(RecapPage.pages(for: recap) == [.opening, .time, .zones, .profile, .summary])
        #expect(recap.promenadeTime == 1200)
        #expect(recap.stagePercent == 75)
        #expect(recap.latestDeparture == nil)
    }

    @Test func emptyPagesAreLeftOut() throws {
        let recap = try #require(Self.recap([], departure: 19))
        #expect(RecapPage.pages(for: recap) == [.opening, .time, .summary])
        #expect(FestivalRecap(
            event: FestivalEvent(id: "e", name: "E", venue: "V", nights: []), zones: [],
            statistics: VisitorStatistics(days: [], asOf: Self.midnight), favourites: []
        ) == nil)
    }

    @Test func romanianCountsAndRanges() {
        #expect(counted(1, one: "seară", many: "seri") == "1 seară")
        #expect(counted(4, one: "seară", many: "seri") == "4 seri")
        #expect(counted(20, one: "artist", many: "artiști") == "20 de artiști")
        #expect(counted(101, one: "artist", many: "artiști") == "101 artiști")
        #expect(festivalDateRange(from: Self.at(0), to: Self.at(48)) == "12–14 iulie")
        #expect(festivalDateRange(from: Self.at(0), to: Self.at(24 * 20)) == "12 iulie – 1 august")
    }
}
