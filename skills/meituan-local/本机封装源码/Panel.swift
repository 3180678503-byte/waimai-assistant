import AppKit
import Foundation

let agreements = ["https://open-pepper.meituan.com/eds/rules/meituan-coupon-skill-service-rule.html",
                  "https://rules-center.meituan.com/rule-detail/4/1",
                  "https://rules-center.meituan.com/m/detail/guize/2"]
final class AgreementButtons:NSObject {
    @objc func show(_ sender:NSButton) {
        if agreements.indices.contains(sender.tag),let u=URL(string:agreements[sender.tag]) { NSWorkspace.shared.open(u) }
    }
}
let agreementButtons = AgreementButtons()
func prepareWindow(_ title:String, _ detail:String) -> NSAlert {
    let app=NSApplication.shared
    app.setActivationPolicy(.regular)
    if app.mainMenu == nil {
        let menu=NSMenu()
        let mi=NSMenuItem()
        menu.addItem(mi)
        let edit=NSMenu(title:"编辑")
        edit.addItem(withTitle:"粘贴",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        edit.addItem(withTitle:"全选",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        mi.submenu=edit
        app.mainMenu=menu
    }
    let a=NSAlert()
    a.messageText=title
    a.informativeText=detail
    a.window.title="美团免费领券 · 本机助手"
    a.window.sharingType = .none
    a.window.level = .normal
    app.activate(ignoringOtherApps:true)
    return a
}
func show(_ a:NSAlert,seconds:Double=300) -> NSApplication.ModalResponse {
    let timer=Timer(timeInterval:seconds,repeats:false) { _ in NSApplication.shared.abortModal() }
    RunLoop.main.add(timer,forMode:.common)
    defer {timer.invalidate();a.window.orderOut(nil)}
    return a.runModal()
}
func notifyLocal(_ title:String,_ text:String) {
    let a=prepareWindow(title,text)
    a.addButton(withTitle:"知道了")
    _=show(a)
}
func confirmForget() -> Bool {
    let a=prepareWindow("移除本机授权？","将删除此助手在本机钥匙串中的美团登录凭证和最近一次回查所需的记录。美团App、账号和已到账的券不受影响。下次领取需要重新验证。")
    a.addButton(withTitle:"取消")
    a.addButton(withTitle:"移除本机授权")
    return show(a) == .alertSecondButtonReturn
}
func chooseAction() -> String {
    let a=prepareWindow("美团免费领券","每次只在你调用时运行。领取前先检查登录和今日记录。领完后可到美团「我的 → 红包卡券」查看适用商家。")
    let actions=["claim","query","status","authorize","forget","cancel"]
    for title in ["领今日免费券","回查最近一次","检查登录","首次授权或续期","移除本机授权","关闭"] { a.addButton(withTitle:title) }
    a.buttons.first?.keyEquivalent=""
    let index=show(a).rawValue-NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
    return actions.indices.contains(index) ? actions[index] : "cancel"
}
func openChallenge(_ link:String) throws {
    guard let u=URL(string:link),u.scheme=="https",let h=u.host?.lowercased(),
        h=="meituan.com" || h.hasSuffix(".meituan.com") || h=="dpurl.cn",
        u.user==nil,u.password==nil,u.port==nil || u.port==443 else {throw LocalFailure("验证地址未通过检查。")}
    let a=prepareWindow("美团要求本人完成安全验证","将打开美团返回的验证页（"+h+"）。验证后请回到本机窗口输入短信验证码。")
    a.addButton(withTitle:"打开美团验证页")
    a.addButton(withTitle:"取消")
    guard show(a) == .alertFirstButtonReturn,NSWorkspace.shared.open(u) else {throw LocalFailure("已停止验证。")}
}
func askDigits(phone: Bool) throws -> String {
    let explanation="""
    仅在你调用时向美团领取免费权益包（可能含其他品类），每天最多尝试一次。此窗口只验证授权，不领券、不下单、不付款，也不改定位。

    手机号和验证码由本机直接交给美团验证。登录凭证、脱敏号码和最近一笔领券记录保存在这台Mac的登录钥匙串，不开启iCloud同步。可随时移除。登录过期后需再次验证。

    请阅读下方三份协议。点击“同意并发送验证码”即同意协议及上述本机保存。美团建议使用中国大陆已备案的安全大模型。
    """
    let a=prepareWindow(phone ? "美团红包助手 · 在本机保留授权" : "输入美团短信验证码",
        phone ? explanation : "只填写刚刚申请的美团登录验证码。确认后在本机钥匙串保留授权，供以后按需领券和查询，不会提交订单。若用途不符，请取消。")
    let entry=NSSecureTextField(frame:NSRect(x:6,y:6,width:456,height:32))
    entry.font=NSFont.systemFont(ofSize:16)
    entry.cell?.usesSingleLineMode=true
    entry.placeholderString=phone ? "美团绑定的11位手机号" : "6位短信验证码，通常60秒有效"
    let box=NSView(frame:NSRect(x:0,y:0,width:468,height:phone ? 84 : 46))
    if phone {
        for (i,name) in ["Skill服务使用规则","美团用户服务协议","隐私政策"].enumerated() {
            let b=NSButton(title:name,target:agreementButtons,action:#selector(AgreementButtons.show(_:)))
            b.tag=i
            b.frame=NSRect(x:2+i*154,y:48,width:152,height:28)
            b.bezelStyle = .inline
            b.contentTintColor = .linkColor
            box.addSubview(b)
        }
    }
    box.addSubview(entry)
    a.accessoryView=box
    a.addButton(withTitle:phone ? "同意并发送验证码" : "验证并保存在本机")
    a.addButton(withTitle:"取消")
    a.window.initialFirstResponder=entry
    while true {
        guard show(a,seconds:phone ? 720 : 180) == .alertFirstButtonReturn else {
            entry.stringValue=""
            throw LocalFailure(phone ? "已取消或超时，未发送短信。" : "已停止验证，未新增授权。")
        }
        var value=entry.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
                     .replacingOccurrences(of:" ",with:"").replacingOccurrences(of:"-",with:"")
        entry.stringValue=""
        if phone && value.hasPrefix("+86"){value=String(value.dropFirst(3))}
        if value.range(of:phone ? "^1[3-9][0-9]{9}$" : "^[0-9]{6}$",options:.regularExpression) != nil{return value}
        entry.placeholderString=phone ? "请输入完整的11位手机号" : "请输入6位数字验证码"
        NSSound.beep()
    }
}
