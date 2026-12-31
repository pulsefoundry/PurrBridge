import AppKit
import WebKit

// Run the packaged panel locally. No native bridge is registered, even for port enumeration.
@main @MainActor
final class DisplayCheck: NSObject, NSApplicationDelegate {
    let suite="PurrBridge.DisplayTest."+UUID().uuidString
    let bar=NSMenu()
    var panel: Panel!
    var view: WKWebView!
    var window: NSWindow!
    static func main() {
        guard CommandLine.arguments.count == 2 else {
            print("Usage: DisplayCheck /path/to/PurrBridge.app/Contents/Resources/web/index.html")
            exit(2)
        }
        let d=DisplayCheck()
        let app=NSApplication.shared
        app.setActivationPolicy(.accessory)
        app.delegate=d
        withExtendedLifetime(d) { app.run() }
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        let file=URL(fileURLWithPath:CommandLine.arguments[1]).standardizedFileURL
        guard FileManager.default.fileExists(atPath:file.path) else {print("Missing local panel");exit(2)}
        let cfg=WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        let defaults=UserDefaults(suiteName:suite)!
        panel=Panel(root:file, defaults:defaults)
        view=WKWebView(frame:NSRect(x:0,y:0,width:1140,height:672),configuration:cfg)
        view.navigationDelegate=panel
        panel.displayMenu.install(on:bar,view:view)
        window=NSWindow(contentRect:view.frame,styleMask:[.titled],backing:.buffered,defer:false)
        window.title="PurrBridge · 显示检查"
        window.contentView=view
        window.isReleasedWhenClosed=false
        panel.window=window
        window.orderBack(nil)
        view.loadFileURL(file,allowingReadAccessTo:file.deletingLastPathComponent())
        Task {
            var result:Int32 = 0
            do { try await run() }
            catch { print("FAIL",error);result=1 }
            defaults.removePersistentDomain(forName:suite)
            exit(result)
        }
    }
    func js(_ body: String) async throws {
        let pre="""
        const el = s=>document.querySelector(s);
        const delay=ms=>new Promise(done=>setTimeout(done,ms));
        const test=(x,n)=>{if(!x)throw Error(n)};
        const until=async (check)=>{for(let n=0;n<100;n++){if(check())return; await delay(40);}test(false,'time out')};
        const press=sel=>{const b=el(sel);test(!!b&&!b.disabled,sel+' disabled');b.click()};
        const reading=()=>[el('#reading').textContent,el('#unit').textContent,el('#phase').textContent].join(' ');
        """
        let value = try await view.callAsyncJavaScript(pre+"\n"+body, arguments: [:], in:nil, contentWorld:.page)
        print(value as? String ?? "ok")
    }
    func waitReady() async throws {
        for _ in 0..<100 {
            try await Task.sleep(nanoseconds:50_000_000)
            if !view.isLoading && view.url != nil {return}
        }
        throw NSError(domain:"WebKit loading timed out",code:1)
    }
    func run() async throws {
        try await waitReady()
        let menu=bar.items[0].submenu!
        precondition(menu.items.map{$0.state} == [.on,.off])
        try await js("""
            await until(()=>el('html').dataset.screen==='vfd');
            test(el('#single').disabled,'trigger');
            press('#fixtures');
            test(el('#fixtureDialog').open && el('#fxReady').disabled && el('#fxStart').disabled,'fixture without link');
            test(el('#fxBar').hasAttribute('hidden'),'open diagram');
            press('[data-fixture=short]');
            test(!el('#fxBar').hasAttribute('hidden') && el('#fxStart').disabled,'short diagram');
            press('#fxClose');
            press('[data-mode=history]');
            test(el('#fixtures').hidden,'fixture during playback');
            test(reading()==='210.41 nF −89.38','archive');
            test(el('#number').getBoundingClientRect().height>75 && el('#angle').getBBox().width>200,'seven segments');
            test(el('#number').querySelectorAll('path:not(.unlit)').length===6,'decimal point');

            return 'VFD '+reading();
            """)
        menu.performActionForItem(at:1)
        precondition(menu.items.map{$0.state} == [.off,.on])
        try await js("""
            await until(()=>el('html').dataset.screen==='lcd');
            test(reading()==='210.41 nF −89.38','value changed');
            press('[data-chart=wave]');
            await until(()=>el('#chart').width>0);
            test(el('#blank').hidden && el('#chart').toDataURL().length>5000,'wave');
            return 'LCD '+reading();
            """)
        try await js("""
            press('#prevFrame');
            test(reading()==='210.40 nF −89.37','trailing zero or angle');
            test(!el('#blank').hidden && el('#exportWave').disabled,'unavailable trace');
            press('#lastFrame');
            test(el('#blank').hidden,'last trace');
            press('[data-chart=log]');
            test(el('#rows').children.length===12,'rows');
            press('[data-chart=detail]');
            test(el('#detailGrid').children.length===12,'detail grid');
            press('[data-chart=trend]');
            test(el('#blank').hidden,'trend');
            return 'WebKit navigation OK';
            """)
        window.setContentSize(NSSize(width:860,height:610))
        try await js("""
            await until(()=>innerWidth===860);
            for(const p of document.querySelectorAll('[data-chart]')){
                press('[data-chart='+p.dataset.chart+']');
                test(document.documentElement.scrollWidth<=innerWidth&&document.documentElement.scrollHeight<=innerHeight,'overflow '+p.dataset.chart);
            }
            press('[data-mode=live]');
            press('#fixtures');
            for(const p of document.querySelectorAll('[data-fixture]')){
                p.click();
                const panel=el('#fixtureDialog');
                test(panel.scrollWidth<=panel.clientWidth && panel.scrollHeight<=panel.clientHeight,'fixture overflow');
                test(el('#fxStart').disabled,'unexpected fixture enable');
            }
            press('#fxClose');
            return 'Window minimum OK';
            """)
        view.reload()
        try await waitReady()
        try await js("await until(()=>el('html').dataset.screen==='lcd');return 'Persisted LCD preference OK';")
        menu.performActionForItem(at:0)
        try await js("await until(()=>el('html').dataset.screen==='vfd');return 'Restored VFD OK';")
    }
}
