import SwiftUI

/// Linia de rupere a biletului: două crestături în margine și o linie punctată între ele.
struct TicketPerforation: View {
    private let notch: CGFloat = 22

    var body: some View {
        HStack(spacing: 8) {
            Circle().fill(Theme.background).frame(width: notch, height: notch).offset(x: -notch / 2)
            Line()
                .stroke(style: StrokeStyle(lineWidth: 4, lineCap: .round, dash: [0, 8]))
                .opacity(0.45)
                .frame(height: 4)
            Circle().fill(Theme.background).frame(width: notch, height: notch).offset(x: notch / 2)
        }
        .accessibilityHidden(true)
    }

    private nonisolated struct Line: Shape {
        func path(in rect: CGRect) -> Path {
            Path { path in
                path.move(to: CGPoint(x: rect.minX, y: rect.midY))
                path.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
            }
        }
    }
}
