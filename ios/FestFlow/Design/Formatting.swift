import Foundation

extension Calendar {
    /// Programul se citește în ora locală a festivalului, oriunde ar fi setat telefonul.
    static let festival: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.locale = .romanian
        calendar.timeZone = TimeZone(identifier: "Europe/Bucharest") ?? .current
        return calendar
    }()

    /// Miezul nopții locale pentru o zi scrisă „2025-07-12”, forma în care vin serile.
    func date(fromDay day: String) -> Date? {
        let parts = day.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        return date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
    }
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

    /// „sâm.”, fără punct: „SÂM”
    var weekdayCode: String {
        festivalFormat(.dateTime.weekday(.abbreviated)).replacing(".", with: "")
    }

    /// „sâmbătă”
    var weekdayName: String {
        festivalFormat(.dateTime.weekday(.wide))
    }

    /// „12”
    var dayNumber: String {
        festivalFormat(.dateTime.day())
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

/// „10–13 iulie”, sau „30 iunie – 2 iulie” când festivalul trece dintr-o lună în alta.
func festivalDateRange(from first: Date, to last: Date) -> String {
    let calendar = Calendar.festival
    let month = { (date: Date) in calendar.monthSymbols[calendar.component(.month, from: date) - 1] }
    if first == last { return "\(first.dayNumber) \(month(first))" }
    if calendar.isDate(first, equalTo: last, toGranularity: .month) {
        return "\(first.dayNumber)–\(last.dayNumber) \(month(last))"
    }
    return "\(first.dayNumber) \(month(first)) – \(last.dayNumber) \(month(last))"
}

/// Numărul cu substantivul lui: „1 concert”, „3 concerte”, „20 de concerte”.
func counted(_ count: Int, one: String, many: String) -> String {
    if count == 1 { return "1 \(one)" }
    let lastTwo = count % 100
    let needsDe = count != 0 && (lastTwo == 0 || lastTwo >= 20)
    return "\(count) \(needsDe ? "de " : "")\(many)"
}

/// „649 lei”, „1.249 lei”.
func priceText(lei: Int) -> String {
    "\(lei.formatted(.number.locale(.romanian))) lei"
}
