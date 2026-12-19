// Reads the QR code in a PNG with macOS's own detector (the end-to-end test checks the panel's setup screens with it).
// swift tests/qr_read.swift image.png  ->  the code's text, or nothing
import CoreImage
import Foundation

let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let img = CIImage(contentsOf: url),
      let det = CIDetector(ofType: CIDetectorTypeQRCode, context: nil, options: [CIDetectorAccuracy: CIDetectorAccuracyHigh])
else { exit(1) }
for f in det.features(in: img) {
  if let q = f as? CIQRCodeFeature, let s = q.messageString { print(s) }
}
