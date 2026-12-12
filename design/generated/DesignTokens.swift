// Generat din design/tokens.json cu `node design/build.mjs`. Nu se editează de mână.

/// Culorile comune cu panoul și simulatorul, ca perechi pentru tema deschisă și cea întunecată.
nonisolated enum DesignTokens {
    /// Fundalul ecranului.
    static let background: (light: UInt32, dark: UInt32) = (0xF8F6FA, 0x07070A)
    /// Carduri și panouri.
    static let surface: (light: UInt32, dark: UInt32) = (0xFFFFFF, 0x111117)
    /// Ce stă pe un card: rânduri, butoane secundare.
    static let surfaceRaised: (light: UInt32, dark: UInt32) = (0xF3F1F6, 0x18181F)
    /// Separatoare.
    static let line: (light: UInt32, dark: UInt32) = (0xE9E7EE, 0x22222A)
    /// Aleile de pe hartă și conturul câmpurilor din panou.
    static let control: (light: UInt32, dark: UInt32) = (0xB4B2C0, 0x3A3A45)
    /// Conturul butonului secundar și al câmpurilor, pe iPhone.
    static let outline: (light: UInt32, dark: UInt32) = (0x8C8A9A, 0x666674)
    /// Textul principal.
    static let text: (light: UInt32, dark: UInt32) = (0x171620, 0xF5F5F8)
    /// Explicații și etichete.
    static let textSecondary: (light: UInt32, dark: UInt32) = (0x616075, 0xA0A0B4)
    /// Acțiunea principală și elementul selectat.
    static let brand: (light: UInt32, dark: UInt32) = (0xBE185D, 0xFFA0D1)
    /// Capătul degradeului de pe butoane și de pe bilet.
    static let brandEnd: (light: UInt32, dark: UInt32) = (0xB3206F, 0xF3A6E4)
    /// Text pe culoarea de brand.
    static let onBrand: (light: UInt32, dark: UInt32) = (0xFFFFFF, 0x18101D)
    /// Vizitator cu bilet.
    static let ticket: (light: UInt32, dark: UInt32) = (0xBE185D, 0xFFA0D1)
    /// Vizitator de promenadă, acces liber.
    static let promenade: (light: UInt32, dark: UInt32) = (0x0A759E, 0xBCE7FF)
    /// Angajați.
    static let staff: (light: UInt32, dark: UInt32) = (0x4C35B8, 0x9B78F5)
    /// Prognoza din preferințe.
    static let forecast: (light: UInt32, dark: UInt32) = (0x6B7280, 0x85858E)
    /// Zonă sub 80% din capacitate.
    static let loadLow: (light: UInt32, dark: UInt32) = (0x0A7D1D, 0x4A9A36)
    /// Zonă între 80% și 100%.
    static let loadHigh: (light: UInt32, dark: UInt32) = (0x8A5A00, 0xDDBB63)
    /// Zonă peste capacitate.
    static let loadFull: (light: UInt32, dark: UInt32) = (0xB3261E, 0xF2666E)
    /// Eroare sau acțiune distructivă.
    static let error: (light: UInt32, dark: UInt32) = (0xB3261E, 0xF2666E)
    /// Prognoza corectată cu ETA.
    static let corrected: (light: UInt32, dark: UInt32) = (0x4C35B8, 0x9B78F5)
    /// Lumina din fundal, niciodată pentru date.
    static let glow: (light: UInt32, dark: UInt32) = (0xC1A5FC, 0xC1A5FC)
    /// Punctul „ești aici” de pe hartă.
    static let position: (light: UInt32, dark: UInt32) = (0x0A6CFF, 0x4C9BFF)

    /// Cele șase fundaluri plate ale poveștii „Festivalul tău”, aceleași pe ambele teme.
    static let storyNight: (background: UInt32, text: UInt32, accent: UInt32) = (0x07070A, 0xF8F6FA, 0xFFA0D1)
    static let storyPink: (background: UInt32, text: UInt32, accent: UInt32) = (0xFFA0D1, 0x18101D, 0x4C35B8)
    static let storySky: (background: UInt32, text: UInt32, accent: UInt32) = (0xBCE7FF, 0x18101D, 0x4C35B8)
    static let storyLilac: (background: UInt32, text: UInt32, accent: UInt32) = (0xC1A5FC, 0x18101D, 0x18101D)
    static let storyPaper: (background: UInt32, text: UInt32, accent: UInt32) = (0xF8F6FA, 0x18101D, 0xBE185D)
    static let storyIndigo: (background: UInt32, text: UInt32, accent: UInt32) = (0x4C35B8, 0xF8F6FA, 0xBCE7FF)

    static let cardRadius: Double = 18
    static let innerRadius: Double = 14
    static let controlRadius: Double = 12
    static let smallRadius: Double = 8

    /// Distanțele, pe o grilă de 4. Marginea laterală a ecranului este `spaceL`.
    static let spaceXs: Double = 4
    static let spaceS: Double = 8
    static let spaceM: Double = 12
    static let spaceL: Double = 16
    static let spaceXl: Double = 24
    static let spaceXxl: Double = 32

    /// Duratele de mișcare, în secunde. Cu „Reducere mișcare” rămâne doar `durationReduced`.
    static let durationQuick: Double = 0.18
    static let durationStandard: Double = 0.3
    static let durationEmphasized: Double = 0.55
    static let durationReduced: Double = 0.2

    /// Stilul de text din iOS de care e legat un rol, ca textul să crească odată cu mărimea aleasă în sistem.
    nonisolated enum TextStyle: Sendable { case largeTitle, title2, headline, body, subheadline, caption }
    nonisolated enum TextWeight: Sendable { case bold, semibold, regular, medium }
    nonisolated struct TextRole: Sendable {
        let style: TextStyle
        let weight: TextWeight
        /// Mărimea la setarea obișnuită a sistemului, în puncte.
        let size: Double
        /// Cifre de lățime egală.
        let tabular: Bool
    }

    // Cele opt roluri de text de pe iPhone.
    /// Titlul fiecărei file.
    static let textScreen = TextRole(style: .largeTitle, weight: .bold, size: 34, tabular: false)
    /// Totalul de ore, prețul total.
    static let textFigure = TextRole(style: .largeTitle, weight: .bold, size: 34, tabular: true)
    /// Mesajul principal al unui card, artistul din program.
    static let textTitle = TextRole(style: .title2, weight: .bold, size: 22, tabular: false)
    /// Titlul unui card, textul butoanelor.
    static let textHeading = TextRole(style: .headline, weight: .semibold, size: 17, tabular: false)
    /// Numele unei zone, un rând de listă.
    static let textLead = TextRole(style: .body, weight: .regular, size: 17, tabular: false)
    /// Explicații, de obicei în culoarea secundară.
    static let textBody = TextRole(style: .subheadline, weight: .regular, size: 15, tabular: false)
    /// Legende, etichete pastilă.
    static let textLabel = TextRole(style: .caption, weight: .medium, size: 12, tabular: false)
    /// Ore, durate, prețuri în rânduri.
    static let textTime = TextRole(style: .subheadline, weight: .regular, size: 15, tabular: true)
}
