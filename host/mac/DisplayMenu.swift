import AppKit
import WebKit

/// Purely local display preference. The two appearances use the same PB2 session.
@MainActor
final class DisplayMenu: NSObject {
    private let defaults: UserDefaults
    private let key = "PurrBridgeDisplay"
    private weak var webView: WKWebView?
    private let menu = NSMenu(title: "显示")
    private let screens = [(id:"vfd", name:"荧光屏"), (id:"lcd", name:"液晶屏")]

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        super.init()
    }

    func install(on bar: NSMenu, view: WKWebView) {
        webView = view
        let heading = bar.addItem(withTitle: menu.title, action: nil, keyEquivalent: "")
        heading.submenu = menu
        for screen in screens {
            let item = menu.addItem(withTitle:screen.name, action:#selector(choose(_:)), keyEquivalent:"")
            item.representedObject = screen.id
            item.target = self
        }
        refreshChecks()
    }

    func showPreference(in view: WKWebView) {
        // Static script and a single string argument. This does not reload the web
        // view or re-enter any of the instrument's measurement or port handlers.
        view.callAsyncJavaScript("document.documentElement.dataset.screen = appearance",
            arguments: ["appearance": appearance], in: nil, in: .page,
            completionHandler: nil)
    }

    private var appearance: String {
        defaults.string(forKey: key) == "lcd" ? "lcd" : "vfd"
    }

    private func refreshChecks() {
        for item in menu.items {
            item.state = (item.representedObject as? String) == appearance ? .on : .off
        }
    }

    @objc private func choose(_ sender: NSMenuItem) {
        guard let id = sender.representedObject as? String,
              screens.contains(where: { $0.id == id }), let view = webView else { return }
        defaults.set(id, forKey: key)
        refreshChecks()
        showPreference(in: view)
    }
}
