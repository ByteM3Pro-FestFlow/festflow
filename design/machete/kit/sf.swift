// Desenează pictograme SF Symbols ca PNG negru pe transparent, pentru machete.
// Folosire: swift design/machete/kit/sf.swift <director> <nume> [<nume> ...]
// În machetă: <i class="sf" style="--s:url(../kit/symbols/star.fill.png)"></i>, colorată cu `color`.
import AppKit

let args = CommandLine.arguments.dropFirst()
guard let dir = args.first else { fatalError("lipsește directorul") }
var missing: [String] = []
for name in args.dropFirst() {
    let config = NSImage.SymbolConfiguration(pointSize: 96, weight: .medium)
    guard let symbol = NSImage(systemSymbolName: name, accessibilityDescription: nil)?.withSymbolConfiguration(config) else {
        missing.append(name)
        continue
    }
    // Pânză pătrată, cu pictograma centrată, ca toate să aibă aceeași cutie.
    let side: CGFloat = 160
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: Int(side * 2), pixelsHigh: Int(side * 2), bitsPerSample: 8, samplesPerPixel: 4,
        hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
    )!
    rep.size = NSSize(width: side, height: side)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let size = symbol.size
    let scale = min(1, (side - 8) / max(size.width, size.height))
    let w = size.width * scale, h = size.height * scale
    symbol.draw(in: NSRect(x: (side - w) / 2, y: (side - h) / 2, width: w, height: h))
    NSGraphicsContext.restoreGraphicsState()
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(dir)/\(name).png"))
}
if !missing.isEmpty { print("Nu există: \(missing.joined(separator: ", "))") }
