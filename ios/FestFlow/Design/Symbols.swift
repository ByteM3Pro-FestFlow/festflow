/// Pictogramele aplicației (SF Symbols), câte una pentru fiecare sens. Ecranele iau numele de aici, ca același
/// sens să aibă aceeași pictogramă peste tot. O pictogramă nu stă niciodată singură: lângă ea e un cuvânt sau,
/// la butoanele doar cu pictogramă, o etichetă pentru VoiceOver.
nonisolated enum Symbol {
    // Cele cinci file. Varianta plină a filei alese o pune sistemul.
    static let festivals = "rectangle.stack"
    static let ticket = "ticket"
    static let lineUp = "music.note.list"
    static let map = "map"
    static let recap = "sparkles"

    // Favoriți.
    static let favourite = "star"
    static let favouriteOn = "star.fill"
    /// Mânerul cu care se mută un favorit în listă.
    static let reorder = "line.3.horizontal"

    // Navigare și acțiuni.
    static let close = "xmark"
    static let disclosure = "chevron.right"
    static let share = "square.and.arrow.up"
    static let play = "play.fill"
    static let pause = "pause.fill"
    static let retry = "arrow.clockwise"
    /// Schimbarea festivalului ales.
    static let change = "arrow.triangle.2.circlepath"

    // Stări.
    static let done = "checkmark.circle.fill"
    static let pending = "circle.dotted"
    static let empty = "circle"
    static let check = "checkmark"
    static let missed = "minus"
    /// Ceva confirmat de server sau de plată.
    static let confirmed = "checkmark.seal.fill"
    static let warning = "exclamationmark.circle"
    static let offline = "wifi.exclamationmark"
    static let info = "info.circle"

    // Bilet.
    static let scan = "qrcode.viewfinder"
    static let cameraOff = "video.slash"
    static let phone = "iphone"

    // Localizare, notificări și activări.
    static let location = "location.fill"
    static let locationOff = "location.slash"
    static let notifications = "bell.badge"
    /// Explicația localizării: ce primește omul, ce se trimite și ce nu se trimite.
    static let received = "mappin.and.ellipse"
    static let inBackground = "clock"
    static let sent = "paperplane"
    static let notSent = "eye.slash"
    static let settings = "gearshape"
    static let activation = "megaphone.fill"

    // Felul unei zone de pe hartă.
    static let stage = "music.mic"
    static let bar = "wineglass"
    static let food = "fork.knife"
    static let stand = "bag"
    /// Nu `sparkles`: acela e fila „Al tău”.
    static let attraction = "balloon.2"
    static let promenade = "figure.walk"

    // Locurile de pe hartă. Mâncarea, băuturile, magazinele, experiențele și activările le au pe cele de mai sus.
    static let service = "lifepreserver"
    static let toilet = "toilet"
    static let medical = "cross.case"
    static let gate = "door.left.hand.open"
    static let search = "magnifyingglass"
    /// Toate locurile, fără filtru.
    static let allPlaces = "mappin"

    // Aglomerația unei zone, lângă cuvântul ei.
    static let crowdFree = "checkmark"
    static let crowdModerate = "equal"
    static let crowdBusy = "arrow.up.right"
    static let crowdBusiest = "flame.fill"
    static let crowdNearlyFull = "exclamationmark"
    static let crowdFull = "xmark"
    static let crowdUnknown = "questionmark"
}
