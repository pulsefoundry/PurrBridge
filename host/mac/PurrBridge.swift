import AppKit
import WebKit

@main
final class App: NSObject, NSApplicationDelegate {
    private var panel: Panel!
    private var window: NSWindow!
    private var view: WKWebView!

    static func main() {
        let app = NSApplication.shared
        let delegate = App()
        app.setActivationPolicy(.regular)
        app.delegate = delegate
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let folder = Bundle.main.resourceURL!.appendingPathComponent("web", isDirectory: true)
        let file = folder.appendingPathComponent("index.html").standardizedFileURL
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        panel = Panel(root: file)
        cfg.userContentController.addScriptMessageHandler(panel, contentWorld: .page, name: "bridge")
        view = WKWebView(frame: .zero, configuration: cfg)
        view.navigationDelegate = panel
        view.allowsBackForwardNavigationGestures = false
        let available = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1280, height: 880)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: min(1140,available.width-32),
                                             height: min(672,available.height-60)),
                          styleMask: [.titled,.closable,.miniaturizable,.resizable],
                          backing: .buffered, defer: false)
        window.title = "PurrBridge R1B"
        window.contentMinSize = NSSize(width: 860, height: 610)
        window.contentView = view
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("PurrBridgeStation")
        panel.window = window
        let bar = NSMenu()
        func addMenu(_ title: String, _ entries: [(String, Selector, String)]) {
            let parent = bar.addItem(withTitle: title, action: nil, keyEquivalent: "")
            let menu = NSMenu(title: title)
            for (name, action, key) in entries {
                menu.addItem(withTitle: name, action: action, keyEquivalent: key)
            }
            parent.submenu = menu
        }
        addMenu("PurrBridge", [("关于 PurrBridge",#selector(NSApplication.orderFrontStandardAboutPanel(_:)),""),
                                ("隐藏 PurrBridge",#selector(NSApplication.hide(_:)),"h"),
                                ("退出 PurrBridge",#selector(NSApplication.terminate(_:)),"q")])
        addMenu("编辑", [("撤销",Selector(("undo:")),"z"),("剪切",#selector(NSText.cut(_:)),"x"),
                           ("复制",#selector(NSText.copy(_:)),"c"),("粘贴",#selector(NSText.paste(_:)),"v"),
                           ("全选",#selector(NSText.selectAll(_:)),"a")])
        panel.displayMenu.install(on: bar, view: view)
        addMenu("窗口", [("最小化",#selector(NSWindow.miniaturize(_:)),"m"),
                           ("关闭",#selector(NSWindow.performClose(_:)),"w")])
        NSApp.mainMenu = bar
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        view.loadFileURL(file, allowingReadAccessTo: folder)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { panel?.stop() }
}
