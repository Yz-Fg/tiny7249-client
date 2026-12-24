import SwiftUI
import WebKit

private let accent = Color(red: 0.34, green: 0.71, blue: 1.0)
private let accent2 = Color(red: 0.49, green: 0.89, blue: 0.77)
private let bgTop = Color(red: 0.06, green: 0.11, blue: 0.20)
private let bgBottom = Color(red: 0.09, green: 0.17, blue: 0.29)

struct ContentView: View {
    @AppStorage("tiny7249.servers") private var serversJSON: String = "[]"
    @State private var page = Page.home
    @State private var activeURL: URL? = nil
    @State private var showAdd = false
    @State private var editing: ServerEntry? = nil
    @State private var showDirect = false

    private enum Page { case home, single, multi }

    private var servers: [ServerEntry] {
        get { (try? JSONDecoder().decode([ServerEntry].self, from: Data(serversJSON.utf8))) ?? [] }
        nonmutating set {
            if let d = try? JSONEncoder().encode(newValue) {
                serversJSON = String(decoding: d, as: UTF8.self)
            }
        }
    }

    var body: some View {
        ZStack {
            LinearGradient(colors: [bgBottom, bgTop], startPoint: .top, endPoint: .bottom)
                .ignoresSafeArea()

            if let url = activeURL {
                GameScreen(url: url) { activeURL = nil }
            } else {
                switch page {
                case .home: homeView
                case .single: singleView
                case .multi: multiView
                }
            }
        }
        .sheet(isPresented: $showAdd) {
            ServerFormView(editing: nil) { name, url in
                var list = servers
                list.append(ServerEntry(name: name, url: url))
                servers = list
            }
        }
        .sheet(item: $editing) { entry in
            ServerFormView(editing: entry) { name, url in
                var list = servers
                if let i = list.firstIndex(where: { $0.id == entry.id }) {
                    list[i].name = name
                    list[i].url = url
                    servers = list
                }
            }
        }
        .sheet(isPresented: $showDirect) {
            DirectConnectView { url in
                activeURL = URL(string: url)
            }
        }
    }

    // ---------------- 主菜单 ----------------
    private var homeView: some View {
        VStack(spacing: 18) {
            Spacer()
            Text("7249 小世界")
                .font(.system(size: 32, weight: .heavy))
                .foregroundColor(.white)
            Text("选择游戏模式")
                .font(.subheadline)
                .foregroundColor(.white.opacity(0.65))

            mainButton("单人游戏", subtitle: "本地存档 · 作弊 OP4", action: { page = .single })
            mainButton("多人游戏", subtitle: "服务器列表 · 直接连接", action: { page = .multi })

            Text("原生全屏客户端，无浏览器地址栏")
                .font(.caption)
                .foregroundColor(.white.opacity(0.5))
                .padding(.top, 24)
            Spacer()
        }
        .padding(24)
    }

    private func mainButton(_ title: String, subtitle: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(title).font(.system(size: 20, weight: .bold))
                    Text(subtitle).font(.caption).opacity(0.8)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.system(size: 16, weight: .bold))
            }
            .foregroundColor(Color(red: 0.02, green: 0.08, blue: 0.14))
            .padding(.horizontal, 20)
            .padding(.vertical, 18)
            .background(LinearGradient(colors: [accent, accent2], startPoint: .leading, endPoint: .trailing))
            .cornerRadius(14)
        }
    }

    // ---------------- 单人游戏（iOS 引导联机） ----------------
    private var singleView: some View {
        VStack(spacing: 16) {
            HStack {
                Button("← 返回") { page = .home }
                    .foregroundColor(accent)
                Spacer()
                Text("单人游戏").font(.title2).fontWeight(.bold).foregroundColor(.white)
                Spacer()
                Button(" ") {}.opacity(0)
            }
            .padding(.bottom, 8)

            VStack(alignment: .leading, spacing: 14) {
                Text("iOS 无法在手机内运行单人世界服务端")
                    .font(.headline).foregroundColor(.white)
                Text("单人存档与作弊 OP4 由电脑端客户端创建和启动。在电脑端进入单人世界后，用手机连接电脑显示的局域网地址，即可全屏游玩这个单人存档（同时仅限一人）。")
                    .font(.subheadline).foregroundColor(.white.opacity(0.75))
                    .lineSpacing(4)
                Divider().background(Color.white.opacity(0.15))
                Text("步骤：电脑端「单人游戏 → 进入存档」→ 复制局域网地址 → 在此处「添加服务器」或「直接连接」")
                    .font(.caption).foregroundColor(accent2).lineSpacing(4)
            }
            .padding(18)
            .background(Color.white.opacity(0.07))
            .cornerRadius(14)

            mainButton("去连接电脑单人世界", subtitle: "打开服务器列表", action: { page = .multi })
            Spacer()
        }
        .padding(20)
    }

    // ---------------- 多人游戏 ----------------
    private var multiView: some View {
        VStack(spacing: 12) {
            HStack {
                Button("← 返回") { page = .home }
                    .foregroundColor(accent)
                Spacer()
                Text("多人游戏").font(.title2).fontWeight(.bold).foregroundColor(.white)
                Spacer()
                Button("添加") { showAdd = true }
                    .foregroundColor(accent)
            }

            if servers.isEmpty {
                Spacer()
                Text("还没有保存的服务器\n点右上角「添加」，或使用「直接连接」")
                    .multilineTextAlignment(.center)
                    .foregroundColor(.white.opacity(0.55))
                    .font(.subheadline)
                Spacer()
            } else {
                List {
                    ForEach(servers) { s in
                        Button {
                            activeURL = URL(string: s.url)
                        } label: {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(s.name).font(.system(size: 16, weight: .semibold)).foregroundColor(.white)
                                Text(s.url).font(.caption).foregroundColor(.white.opacity(0.6))
                            }
                            .padding(.vertical, 4)
                        }
                    }
                    .onDelete { idx in
                        var list = servers
                        list.remove(atOffsets: idx)
                        servers = list
                    }
                }
                .listStyle(.insetGrouped)
                .environment(\.colorScheme, .dark)
            }

            HStack(spacing: 12) {
                Button("添加服务器") { showAdd = true }
                    .buttonStyle(SmallButtonStyle(primary: false))
                Button("直接连接") { showDirect = true }
                    .buttonStyle(SmallButtonStyle(primary: true))
            }
        }
        .padding(.horizontal, 16)
        .padding(.bottom, 16)
    }
}

private struct SmallButtonStyle: ButtonStyle {
    var primary: Bool
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.system(size: 15, weight: .bold))
            .foregroundColor(primary ? Color(red: 0.02, green: 0.08, blue: 0.14) : .white)
            .frame(maxWidth: .infinity)
            .padding(.vertical, 13)
            .background(primary
                        ? AnyView(LinearGradient(colors: [accent, accent2], startPoint: .leading, endPoint: .trailing))
                        : AnyView(Color.white.opacity(0.1)))
            .cornerRadius(11)
            .opacity(configuration.isPressed ? 0.8 : 1)
    }
}

// ---------------- 添加 / 编辑服务器 ----------------
private struct ServerFormView: View {
    @Environment(\.presentationMode) private var pm
    let editing: ServerEntry?
    let onSave: (String, String) -> Void
    @State private var name: String
    @State private var url: String
    @State private var error = ""

    init(editing: ServerEntry?, onSave: @escaping (String, String) -> Void) {
        self.editing = editing
        self.onSave = onSave
        _name = State(initialValue: editing?.name ?? "")
        _url = State(initialValue: editing?.url ?? "")
    }

    var body: some View {
        NavigationView {
            VStack(alignment: .leading, spacing: 16) {
                Text("服务器名称（可任意填写，只对你有效，别人端不会改变）")
                    .font(.caption).foregroundColor(.white.opacity(0.7))
                TextField("例如：家里的服务器", text: $name)
                    .textFieldStyle(.roundedBorder)

                Text("服务器链接（IP:端口 或完整网址）")
                    .font(.caption).foregroundColor(.white.opacity(0.7))
                TextField("例如：http://192.168.1.3:7249", text: $url)
                    .textFieldStyle(.roundedBorder)
                    .keyboardType(.URL)
                    .autocapitalization(.none)
                    .disableAutocorrection(true)

                if !error.isEmpty {
                    Text(error).font(.caption).foregroundColor(.red)
                }
                Spacer()
                Button("保存") {
                    guard let fixed = normalizeServerURL(url) else {
                        error = "请输入有效的服务器链接"
                        return
                    }
                    onSave(name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? fixed : name, fixed)
                    pm.wrappedValue.dismiss()
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(LinearGradient(colors: [accent, accent2], startPoint: .leading, endPoint: .trailing))
                .foregroundColor(Color(red: 0.02, green: 0.08, blue: 0.14))
                .font(.system(size: 16, weight: .bold))
                .cornerRadius(10)
            }
            .padding(20)
            .background(bgTop.ignoresSafeArea())
            .navigationTitle(editing == nil ? "添加服务器" : "编辑服务器")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button("取消") { pm.wrappedValue.dismiss() }.foregroundColor(accent)
                }
            }
        }
    }
}

// ---------------- 直接连接 ----------------
private struct DirectConnectView: View {
    @Environment(\.presentationMode) private var pm
    let onConnect: (String) -> Void
    @State private var url = ""
    @State private var error = ""

    var body: some View {
        NavigationView {
            VStack(alignment: .leading, spacing: 16) {
                Text("输入服务器链接直接连接（不会保存）")
                    .font(.caption).foregroundColor(.white.opacity(0.7))
                TextField("例如：192.168.1.3:7249", text: $url)
                    .textFieldStyle(.roundedBorder)
                    .keyboardType(.URL)
                    .autocapitalization(.none)
                    .disableAutocorrection(true)
                if !error.isEmpty { Text(error).font(.caption).foregroundColor(.red) }
                Spacer()
                Button("连接") {
                    guard let fixed = normalizeServerURL(url) else {
                        error = "请输入有效的服务器链接"
                        return
                    }
                    pm.wrappedValue.dismiss()
                    onConnect(fixed)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 12)
                .background(LinearGradient(colors: [accent, accent2], startPoint: .leading, endPoint: .trailing))
                .foregroundColor(Color(red: 0.02, green: 0.08, blue: 0.14))
                .font(.system(size: 16, weight: .bold))
                .cornerRadius(10)
            }
            .padding(20)
            .background(bgTop.ignoresSafeArea())
            .navigationTitle("直接连接")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .navigationBarLeading) {
                    Button("取消") { pm.wrappedValue.dismiss() }.foregroundColor(accent)
                }
            }
        }
    }
}

// ---------------- 全屏游戏视图 ----------------
private struct GameScreen: View {
    let url: URL
    let onBack: () -> Void

    var body: some View {
        ZStack(alignment: .top) {
            GameWebView(url: url)
                .ignoresSafeArea()
            Button("← 服务器列表") { onBack() }
                .font(.system(size: 12, weight: .semibold))
                .foregroundColor(.white)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(Color.black.opacity(0.45))
                .cornerRadius(8)
                .padding(.top, 6)
        }
    }
}

private struct GameWebView: UIViewRepresentable {
    let url: URL

    func makeUIView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.allowsInlineMediaPlayback = true
        cfg.mediaTypesRequiringUserActionForPlayback = []
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.backgroundColor = UIColor(red: 0.61, green: 0.77, blue: 0.91, alpha: 1)
        web.scrollView.isScrollEnabled = false
        web.scrollView.bounces = false
        web.scrollView.pinchGestureRecognizer?.isEnabled = false
        web.allowsBackForwardNavigationGestures = false
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
