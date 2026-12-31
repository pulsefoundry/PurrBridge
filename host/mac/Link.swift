import Foundation
import Darwin

struct LinkError: LocalizedError {
    let text: String
    init(_ message: String) { text = message }
    var errorDescription: String? { text }
}

/// Confined to the transport queue. No automatic port open, probing or retry.
final class USBLink {
    private var fd: Int32 = -1
    private var saved = termios()
    private var activePath: String?
    private var identified = false
    private var ready = false

    static func paths() throws -> [String] {
        let task = Process(), pipe = Pipe()
        task.executableURL = URL(fileURLWithPath: "/usr/sbin/ioreg")
        task.arguments = ["-a","-r","-c","IOUSBHostDevice","-l","-w0"]
        task.standardOutput = pipe
        try task.run()
        let raw = pipe.fileHandleForReading.readDataToEndOfFile()
        task.waitUntilExit()
        guard task.terminationStatus == 0 else { throw LinkError("USB 设备枚举失败。") }
        if raw.isEmpty { return [] }
        typealias Node = [String: Any]
        let plist = try PropertyListSerialization.propertyList(from: raw, options: [], format: nil)
        var found = Set<String>()
        func visit(_ nodes: [Node], inherited: Bool) {
            for node in nodes {
                var match = inherited
                if let vid = node["idVendor"] as? NSNumber, let pid = node["idProduct"] as? NSNumber {
                    match = vid.intValue == 0x1a86 && pid.intValue == 0x7523
                }
                if match, let p = node["IOCalloutDevice"] as? String,
                   p.range(of: #"^/dev/cu\.(usbserial-|wchusbserial)[a-zA-Z0-9_.-]+$"#,
                           options: .regularExpression) != nil {
                    found.insert(p)
                }
                if let children = node["IORegistryEntryChildren"] as? [Node] {
                    visit(children, inherited: match)
                }
            }
        }
        if let nodes = plist as? [Node] { visit(nodes, inherited: false) }
        else if let node = plist as? Node { visit([node], inherited: false) }
        return found.sorted()
    }

    func connect(_ path: String) throws {
        disconnect()
        guard try Self.paths().contains(path) else { throw LinkError("请重新选择电桥串口。") }
        let f = Darwin.open(path, O_RDWR | O_NOCTTY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW)
        guard f >= 0 else { throw LinkError("串口无法打开，可能正被占用。") }
        var settings = termios()
        guard ioctl(f, TIOCEXCL) == 0, tcgetattr(f, &settings) == 0 else {
            Darwin.close(f)
            throw LinkError("无法独占串口。")
        }
        fd = f
        saved = settings
        settings.c_iflag = 0
        settings.c_oflag = 0
        settings.c_lflag = 0
        settings.c_cflag = tcflag_t(CS8 | CREAD | CLOCAL)
        withUnsafeMutableBytes(of: &settings.c_cc) {
            $0[Int(VMIN)] = 0; $0[Int(VTIME)] = 0
        }
        guard cfsetspeed(&settings, speed_t(B115200)) == 0,
              tcsetattr(fd, TCSANOW, &settings) == 0 else {
            disconnect()
            throw LinkError("无法设置 115200 8N1。")
        }
        usleep(120000)
        guard tcflush(fd, TCIOFLUSH) == 0 else {
            disconnect()
            throw LinkError("串口初始化失败。")
        }
        activePath = path
    }

    func disconnect() {
        if fd >= 0 {
            _ = tcsetattr(fd, TCSANOW, &saved)
            _ = Darwin.close(fd)
        }
        fd = -1
        activePath = nil
        identified = false
        ready = false
    }
    deinit { disconnect() }

    static func crc(_ payload: String) -> String {
        var crc: UInt16 = 0xffff
        for byte in payload.utf8 {
            crc ^= UInt16(byte) << 8
            for _ in 0..<8 {
                crc = (crc << 1) ^ ((crc & 0x8000) != 0 ? 0x1021 : 0)
            }
        }
        return String(format: "%04X", crc)
    }

    private static func checked(_ line: String) throws -> String {
        let body = String(line.dropLast(6))
        guard !body.isEmpty, body.utf8.allSatisfy({ (32...126).contains($0) }),
              line == body + "*" + crc(body) + "\n" else { throw LinkError("串口校验失败。") }
        return body
    }

    private func validate(_ line: String) throws {
        guard fd >= 0, activePath != nil else { throw LinkError("尚未连接电桥。") }
        if line == "ID?\n" || line == "S?\n" { return }
        guard ready && identified, line.utf8.count < 60 else { throw LinkError("握手未完成。") }
        let a = try Self.checked(line).components(separatedBy: ",")
        guard a.count >= 2, let seq = Int(a[1]), (1...999999).contains(seq) else {
            throw LinkError("序列号无效。")
        }
        if a.count == 2 && a[0] == "W" { return }
        guard a.count == 5, a[0] == "M", let hz = Int(a[2]), (100...20000).contains(hz),
              let mv = Int(a[3]), (100...300).contains(mv) || (mv == 0 && a[4] == "0"),
              ["A", "0", "1", "2", "3"].contains(a[4]) else { throw LinkError("不支持此指令。") }
    }

    func exchange(_ line: String) throws -> String {
        try validate(line)
        let bytes = Array(line.utf8)
        var sent = 0, answer: [UInt8] = []
        var chunk = [UInt8](repeating: 0, count: 1536)
        let deadline = ProcessInfo.processInfo.systemUptime + 2.5
        while ProcessInfo.processInfo.systemUptime < deadline {
            var events = pollfd(fd: fd, events: Int16(POLLIN | (sent < bytes.count ? POLLOUT : 0)), revents: 0)
            let result = poll(&events, 1, 50)
            if result < 0 && errno == EINTR { continue }
            guard result >= 0, events.revents & Int16(POLLERR | POLLNVAL | POLLHUP) == 0 else {
                throw LinkError("串口已断开。")
            }
            if events.revents & Int16(POLLIN) != 0 {
                let n = Darwin.read(fd, &chunk, chunk.count)
                if n < 0 && (errno == EAGAIN || errno == EINTR) { continue }
                guard n > 0 && sent == bytes.count && answer.count+n <= 1500 else {
                    throw LinkError("串口已断开或出现意外数据。")
                }
                answer.append(contentsOf: chunk.prefix(n))
                if answer.contains(10) {
                    guard let reply = String(bytes: answer, encoding: .ascii) else {
                        throw LinkError("串口数据编码异常。")
                    }
                    let body = try Self.checked(reply)
                    if line == "ID?\n" {
                        identified = body.hasPrefix("PB2,R1B,2.") && body.contains(",READY,")
                        ready = false
                    } else if line == "S?\n" {
                        ready = identified && body.hasPrefix("S,IDLE,")
                    }
                    return reply
                }
            }
            if events.revents & Int16(POLLOUT) != 0 && sent < bytes.count {
                let n = bytes.withUnsafeBytes { b in
                    Darwin.write(fd, b.baseAddress!.advanced(by: sent), b.count - sent)
                }
                if n < 0 && (errno == EAGAIN || errno == EINTR) { continue }
                guard n > 0 else { throw LinkError("发送失败，请检查 USB 连接。") }
                sent += n
            }
        }
        throw LinkError("电桥未在 2.5 秒内应答。指令未重发。")
    }
}
