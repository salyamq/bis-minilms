// Optional macOS authoring tool. Prebuilt MP4s are bundled; startup does not need Swift or FFmpeg.
import AppKit
import Foundation
let catalog = URL(fileURLWithPath: CommandLine.arguments[1])
let destination = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
let entries = try JSONSerialization.jsonObject(with: Data(contentsOf: catalog)) as! [[String: Any]]
try FileManager.default.createDirectory(at: destination, withIntermediateDirectories: true)
for entry in entries {
    let stem = (entry["file"] as! NSString).deletingPathExtension
    let slides = entry["slides"] as! [[String]]
    for (index, slide) in slides.enumerated() {
        let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1280, pixelsHigh: 720, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: bitmap)
        NSColor(calibratedRed: 0.06, green: 0.10, blue: 0.18, alpha: 1).setFill()
        NSRect(x: 0, y: 0, width: 1280, height: 720).fill()
        func text(_ text: String, _ size: CGFloat, _ color: NSColor, _ y: CGFloat, _ height: CGFloat) {
            let attrs: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: size, weight: .medium), .foregroundColor: color]
            (text as NSString).draw(in: NSRect(x: 80, y: y, width: 1120, height: height), withAttributes: attrs)
        }
        text("MINILMS  /  \(entry["course_code"]!)", 24, .systemTeal, 610, 40)
        text(slide[0], 44, .white, 410, 140)
        text(slide[1], 30, .white, 280, 110)
        text(slide[2], 26, NSColor(white: 0.76, alpha: 1), 140, 110)
        text("DEMO LECTURE  /  \(index + 1) OF \(slides.count)", 20, NSColor(white: 0.6, alpha: 1), 45, 35)
        NSGraphicsContext.restoreGraphicsState()
        let data = bitmap.representation(using: .png, properties: [:])!
        try data.write(to: destination.appendingPathComponent("\(stem)-\(index).png"))
    }
}
