import Foundation

extension Calendar {
    /// Programul se citește în ora locală a festivalului, oriunde ar fi setat telefonul.
    static let festival: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = .romanian
        calendar.timeZone = TimeZone(identifier: "Europe/Bucharest") ?? .current
        return calendar
    }()
}

extension Locale {
    static let romanian = Locale(identifier: "ro_RO")
}

extension Date {
    private func festivalFormat(_ style: Date.FormatStyle) -> String {
        var style = style
        style.locale = .romanian
        style.calendar = .festival
        style.timeZone = Calendar.festival.timeZone
        return formatted(style)
    }

    /// „21:40”
    var clockText: String {
        festivalFormat(.dateTime.hour(.twoDigits(amPM: .omitted)).minute(.twoDigits))
    }

    /// „Sâmbătă, 12 decembrie”
    var longDayText: String {
        let text = festivalFormat(.dateTime.weekday(.wide).day().month(.wide))
        return text.prefix(1).uppercased(with: .romanian) + text.dropFirst()
    }

    /// „12 dec.”
    var shortDayText: String {
        festivalFormat(.dateTime.day().month(.abbreviated))
    }
}

extension TimeInterval {
    /// „2 h 22 min” sau „38 min”, rotunjit la minut.
    var durationText: String {
        let minutes = Int((self / 60).rounded())
        return minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h \(minutes % 60) min"
    }

    /// Varianta citită de VoiceOver.
    var spokenDuration: String {
        Duration.seconds(self).formatted(
            .units(allowed: [.hours, .minutes], width: .wide).locale(.romanian)
        )
    }
}
