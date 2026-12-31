import AppKit
import WebKit
import UniformTypeIdentifiers

/// The web view loads only the bundled UI. No server, plug-ins, or network access.
final class Panel: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
    let root: URL
    private let serial = DispatchQueue(label: "PurrBridge.usb")
    private let link = USBLink()
    private var pending = false
    weak var window: NSWindow?

    let displayMenu: DisplayMenu

    init(root: URL, defaults: UserDefaults = .standard) {
        self.root = root
        self.displayMenu = DisplayMenu(defaults: defaults)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView.url?.standardizedFileURL == root else { return }
        displayMenu.showPreference(in: webView)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        decisionHandler(url?.isFileURL == true && url?.standardizedFileURL == root ? .allow : .cancel)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        serial.async { self.link.disconnect() }
        webView.reload()
    }

    func stop() { serial.sync { link.disconnect() } }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?,String?) -> Void) {
        guard message.frameInfo.isMainFrame,
              message.webView?.url?.standardizedFileURL == root,
              let request = message.body as? [String: String], let op = request["op"] else {
            replyHandler(nil, "拒绝未识别的页面请求。")
            return
        }
        let arg = request["arg"] ?? ""
        if op == "save" {
            guard let window, arg.utf8.count < 12_000_000, arg.hasPrefix("UTC_or_date,") else {
                replyHandler(nil, "记录无效或文件过大。")
                return
            }
            let picker = NSSavePanel()
            picker.allowedContentTypes = [.commaSeparatedText]
            let label = arg.hasPrefix("UTC_or_date,source,seq,fixture,") ? "fixture" :
                arg.hasPrefix("UTC_or_date,source,seq,actual_Hz,") ? "wave" : "readings"
            picker.nameFieldStringValue = "PurrBridge-" + label + "-" + String(Int(Date().timeIntervalSince1970)) + ".csv"
            picker.beginSheetModal(for: window) { answer in
                guard answer == .OK, let url = picker.url else { replyHandler(false, nil); return }
                do {
                    try arg.write(to: url, atomically: true, encoding: .utf8)
                    replyHandler(true, nil)
                } catch { replyHandler(nil, error.localizedDescription) }
            }
            return
        }
        guard !pending else { replyHandler(nil, "上一条指令仍在处理。"); return }
        pending = true
        serial.async { [self] in
            do {
                let result: Any
                switch op {
                case "ports": result = try USBLink.paths()
                case "connect": try link.connect(arg); result = true
                case "close": link.disconnect(); result = true
                case "exchange": result = try link.exchange(arg)
                default: throw LinkError("无法识别的操作。")
                }
                DispatchQueue.main.async {
                    self.pending = false
                    replyHandler(result, nil)
                }
            } catch {
                link.disconnect()
                DispatchQueue.main.async {
                    self.pending = false
                    replyHandler(nil, error.localizedDescription)
                }
            }
        }
    }
}
