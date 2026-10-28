import CoreGraphics
import Foundation

if CommandLine.arguments.count == 2 && CommandLine.arguments[1] == "--check" {
    print(CGPreflightScreenCaptureAccess() ? "available" : "denied")
    exit(CGPreflightScreenCaptureAccess() ? 0 : 2)
}

guard CommandLine.arguments.count == 2 else {
    fputs("usage: macos_window_id.swift OWNER\n", stderr)
    exit(2)
}
let owner = CommandLine.arguments[1]
let options: CGWindowListOption = [.optionAll, .excludeDesktopElements]
let windows = CGWindowListCopyWindowInfo(options, kCGNullWindowID) as? [[String: Any]] ?? []
let matches = windows.compactMap { item -> (UInt32, Double)? in
    guard item[kCGWindowOwnerName as String] as? String == owner,
          item[kCGWindowLayer as String] as? Int == 0,
          let number = item[kCGWindowNumber as String] as? UInt32,
          let bounds = item[kCGWindowBounds as String] as? [String: Any],
          let width = bounds["Width"] as? Double,
          let height = bounds["Height"] as? Double,
          width >= 300, height >= 200 else { return nil }
    return (number, width * height)
}.sorted { $0.1 > $1.1 }

guard let match = matches.first else {
    fputs("No capturable window found for \(owner).\n", stderr)
    exit(3)
}
print(match.0)
