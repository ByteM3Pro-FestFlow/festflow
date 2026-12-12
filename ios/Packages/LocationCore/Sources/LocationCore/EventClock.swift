import Foundation

/// Ceasul evenimentului, așa cum îl descrie `GET /v1/clock`. În demo seara curge accelerat, iar regulile
/// de vizită se aplică pe el, nu pe ora telefonului (contracts/README.md, „Timp simulat”).
public struct EventClock: Hashable, Sendable, Codable {
    public let anchorEvent: Date
    public let anchorWall: Date
    /// Câte secunde de eveniment trec într-o secundă reală.
    public let speed: Double
    public let isRunning: Bool

    public init(anchorEvent: Date, anchorWall: Date, speed: Double, isRunning: Bool) {
        self.anchorEvent = anchorEvent
        self.anchorWall = anchorWall
        self.speed = speed
        self.isRunning = isRunning
    }

    /// Fără simulare, cele două ceasuri coincid.
    public static let real = EventClock(
        anchorEvent: .init(timeIntervalSince1970: 0), anchorWall: .init(timeIntervalSince1970: 0),
        speed: 1, isRunning: true
    )

    /// Ora evenimentului la o oră reală.
    public func eventTime(at wall: Date) -> Date {
        anchorEvent.addingTimeInterval(elapsed(wall.timeIntervalSince(anchorWall)))
    }

    /// Cât trece în eveniment într-un interval real, la viteza de acum.
    public func elapsed(_ wallInterval: TimeInterval) -> TimeInterval {
        isRunning ? wallInterval * speed : 0
    }
}
