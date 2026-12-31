// A deliberate, drive-off-only test. Run with the bridge connected, no device under test.
import Foundation
@main
enum SerialCheck {
    static func main() throws {
        let paths = try USBLink.paths()
        print("CH340:",paths)
        guard paths.count == 1 && CommandLine.arguments == [CommandLine.arguments[0],"--empty-baseline"] else {
            throw LinkError("Expected one CH340 and --empty-baseline")
        }
        let usb = USBLink()
        try usb.connect(paths[0])
        defer { usb.disconnect() }
        precondition(USBLink.crc("123456789") == "29B1")
        do {
            _ = try usb.exchange("M,1,1000,0,0*0000\n")
            fatalError("write before handshake")
        } catch is LinkError {}
        let id = try usb.exchange("ID?\n")
        print(id,terminator:"")
        guard id.hasPrefix("PB2,R1B,2."), id.contains(",READY,") else { throw LinkError("ID failed") }
        let state = try usb.exchange("S?\n")
        print(state,terminator:"")
        guard state.hasPrefix("S,IDLE,"), let n = Int(state.split(separator:"*")[0].split(separator:",").last!) else {
            throw LinkError("not idle")
        }
        let seq = n % 999999 + 1
        func packet(_ s:String) -> String { s + "*" + USBLink.crc(s) + "\n" }
        let rec = try usb.exchange(packet("M,\(seq),1000,0,0"))
        print(rec,terminator:"")
        guard rec.hasPrefix("Z,\(seq),M,1000,"),rec.contains(",IDLE*") else { throw LinkError("frame") }
        let wave = try usb.exchange(packet("W,\(seq)"))
        guard wave.hasPrefix("W,\(seq),64,"), wave.split(separator:",").count == 131 else { throw LinkError("wave") }
        let idle = try usb.exchange("S?\n")
        guard idle.hasPrefix("S,IDLE,"),idle.contains(",\(seq)*") else { throw LinkError("idle") }
        print("64 ADC pairs OK",idle,terminator:"")
    }
}
