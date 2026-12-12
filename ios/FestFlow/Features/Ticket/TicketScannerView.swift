import AVFoundation
import SwiftUI
import VisionKit

/// Ce poate face camera pe acest telefon, acum.
enum ScannerAvailability {
    case ready, cameraRefused, unsupported

    /// Cere accesul la cameră, dacă nu a fost cerut.
    static func prepare() async -> ScannerAvailability {
        guard DataScannerViewController.isSupported else { return .unsupported }
        guard await AVCaptureDevice.requestAccess(for: .video) else { return .cameraRefused }
        return DataScannerViewController.isAvailable ? .ready : .unsupported
    }
}

/// Camera pe tot ecranul; se închide singură la primul cod QR citit. Ecranul camerei rămâne închis la culoare
/// pe ambele teme; doar starea fără cameră urmează tema.
struct TicketScannerView: View {
    let onCode: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var failure: String?

    var body: some View {
        NavigationStack {
            Group {
                if let failure {
                    SymbolStateView(symbol: Symbol.cameraOff, title: "Camera s-a oprit", message: failure) {
                        Button("Scrie codul") { dismiss() }.buttonStyle(.primary)
                    }
                    .background(Theme.background)
                } else {
                    DataScanner(
                        onCode: { code in
                            onCode(code)
                            dismiss()
                        },
                        onFailure: { failure = "Închide și scrie codul de pe bilet." }
                    )
                    .ignoresSafeArea()
                    .overlay { ScanTarget().environment(\.colorScheme, .dark) }
                    .toolbarColorScheme(.dark, for: .navigationBar)
                }
            }
            .navigationTitle("Scanează biletul")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button { dismiss() } label: { Label("Închide", systemImage: Symbol.close) }
                }
            }
        }
    }
}

/// Ținta scanării: cele patru colțuri ale zonei în care trebuie să stea codul și, sub ea, ce e de făcut.
private struct ScanTarget: View {
    var body: some View {
        VStack(spacing: Theme.Space.xl) {
            RoundedRectangle(cornerRadius: Theme.Radius.inner)
                .strokeBorder(Theme.text, lineWidth: 3)
                // Din contur rămân doar colțurile.
                .mask {
                    Rectangle()
                        .overlay {
                            Rectangle().padding(.horizontal, Theme.Space.xxl).blendMode(.destinationOut)
                            Rectangle().padding(.vertical, Theme.Space.xxl).blendMode(.destinationOut)
                        }
                        .compositingGroup()
                }
                .aspectRatio(1, contentMode: .fit)
                .containerRelativeFrame(.horizontal) { width, _ in width * 0.64 }
                .accessibilityHidden(true)
            Text("Îndreaptă camera spre codul QR de pe bilet")
                .font(Theme.TextRole.label.font.weight(.semibold))
                .foregroundStyle(Theme.text)
                .multilineTextAlignment(.center)
                .padding(.horizontal, Theme.Space.l)
                .padding(.vertical, Theme.Space.s)
                .background(Theme.surface, in: .capsule)
                .overlay { Capsule().strokeBorder(Theme.line) }
                .padding(.horizontal, Theme.gutter)
        }
        .allowsHitTesting(false)
    }
}

#Preview("Ținta scanării") {
    ScanTarget().frame(maxWidth: .infinity, maxHeight: .infinity).background(StoryPalette.night.background).environment(\.colorScheme, .dark)
}

private struct DataScanner: UIViewControllerRepresentable {
    let onCode: (String) -> Void
    let onFailure: () -> Void
    /// Citirea lui declanșează o actualizare la revenirea din fundal, când scanarea trebuie repornită.
    @Environment(\.scenePhase) private var scenePhase

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let scanner = DataScannerViewController(
            recognizedDataTypes: [.barcode(symbologies: [.qr])],
            qualityLevel: .balanced,
            isHighlightingEnabled: true
        )
        scanner.delegate = context.coordinator
        return scanner
    }

    func updateUIViewController(_ scanner: DataScannerViewController, context: Context) {
        guard scenePhase == .active, !scanner.isScanning, !context.coordinator.isFinished else { return }
        do {
            try scanner.startScanning()
        } catch {
            context.coordinator.fail()
        }
    }

    static func dismantleUIViewController(_ scanner: DataScannerViewController, coordinator: Coordinator) {
        scanner.stopScanning()
    }

    func makeCoordinator() -> Coordinator { Coordinator(onCode: onCode, onFailure: onFailure) }

    final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        private let onCode: (String) -> Void
        private let onFailure: () -> Void
        private(set) var isFinished = false

        init(onCode: @escaping (String) -> Void, onFailure: @escaping () -> Void) {
            self.onCode = onCode
            self.onFailure = onFailure
        }

        func dataScanner(_ scanner: DataScannerViewController, didAdd added: [RecognizedItem], allItems: [RecognizedItem]) {
            for case .barcode(let barcode) in added {
                guard !isFinished, let code = barcode.payloadStringValue, !code.isEmpty else { continue }
                isFinished = true
                scanner.stopScanning()
                onCode(code)
            }
        }

        func dataScanner(
            _ scanner: DataScannerViewController,
            becameUnavailableWithError error: DataScannerViewController.ScanningUnavailable
        ) {
            fail()
        }

        func fail() {
            guard !isFinished else { return }
            isFinished = true
            // Poate fi apelat în timpul unei actualizări SwiftUI, deci starea se schimbă după ea.
            Task { onFailure() }
        }
    }
}
