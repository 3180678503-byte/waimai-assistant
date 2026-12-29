import AppKit
import Foundation

// Use only an inherited anonymous pipe. The process does not accept a code or a phone number on its command line.
guard CommandLine.arguments.count==3, let fd=Int32(CommandLine.arguments[1]),fd>2 else{exit(64)}
let output=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
let mode=CommandLine.arguments[2]
guard ["phone","code","challenge","failed","success"].contains(mode) else{exit(65)}
let parent=getppid()
let app=NSApplication.shared
app.setActivationPolicy(.regular)
let menu=NSMenu()
let mi=NSMenuItem()
menu.addItem(mi)
let edit=NSMenu(title:"编辑")
edit.addItem(withTitle:"粘贴",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
edit.addItem(withTitle:"全选",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
mi.submenu=edit
app.mainMenu=menu
let alert=NSAlert()
let terms=["https://open-pepper.meituan.com/eds/rules/meituan-coupon-skill-service-rule.html","https://rules-center.meituan.com/rule-detail/4/1","https://rules-center.meituan.com/m/detail/guize/2"]
final class Documents:NSObject {
    @objc func show(_ sender:NSButton) { if let url=URL(string:terms[sender.tag]){ NSWorkspace.shared.open(url) } }
}
let docs=Documents()
let entry=NSSecureTextField(frame:NSRect(x:6,y:6,width:449,height:32))
entry.font=NSFont.systemFont(ofSize:16)
entry.cell?.usesSingleLineMode=true
entry.focusRingType = .default
let isPhone=mode=="phone"
let isForm=isPhone || mode=="code"
var initial:String=""
if mode=="phone" {
    alert.messageText="美团红包助手 · 登录与领取"
    alert.informativeText="""
    由美团官方红包助手验证。请使用美团绑定的手机号。本机将领一次免费权益包，并核对今天的领取记录。可能含非外卖券，不付款、不开会员、不改定位。手机号和短信验证码仅在本机输入，提交给美团官方服务验证，登录缓存用完删除。

    请先阅读下方协议。点击“同意并发送验证码”表示接受以上服务及三份协议。美团安全提示建议使用中国大陆已备案的安全大模型。
    """
    entry.placeholderString="在此输入美团手机号（11位）"
} else if mode=="code" {
    alert.messageText="请输入美团短信验证码"
    alert.informativeText="请核对短信确为本人刚申请的美团登录验证，仅在此处输入6位验证码。验证后将尝试领取一次免费券，并核对今天的领取记录。若用途不符，请取消。"
    entry.placeholderString="6位短信验证码，通常60秒有效"
} else if mode=="challenge" {
    guard let link=readLine(), let u=URL(string:link), u.scheme=="https", let host=u.host,
          host=="meituan.com" || host.hasSuffix(".meituan.com") || host=="dpurl.cn",
          u.user==nil, u.password==nil else {exit(67)}
    alert.messageText="需本人完成美团安全验证"
    alert.informativeText="美团要求先完成安全验证。点击下方按钮打开美团返回的网页（"+host+"）。完成后回到本机窗口输入收到的短信验证码。"
    alert.addButton(withTitle:"打开美团验证页")
    alert.addButton(withTitle:"取消")
    initial=link
} else {
    alert.messageText=(mode=="success") ? "美团红包助手 · 今日结果" : "美团红包助手 · 暂未完成"
    alert.informativeText=String((readLine() ?? "").prefix(610)).replacingOccurrences(of:"|",with:"\n")
    alert.addButton(withTitle:"知道了")
}
if isForm {
    let v=NSView(frame:NSRect(x:0,y:0,width:461,height:isPhone ? 85 : 46))
    if isPhone {
        for (i,name) in ["Skill服务使用规则","美团用户服务协议","隐私政策"].enumerated(){
            let b=NSButton(title:name,target:docs,action:#selector(Documents.show(_:)));b.tag=i
            b.frame=NSRect(x:2+153*i,y:49,width:149,height:26)
            b.bezelStyle = .inline; b.contentTintColor = .linkColor
            v.addSubview(b)
        }
    }
    v.addSubview(entry);alert.accessoryView=v
    alert.addButton(withTitle:isPhone ? "同意并发送验证码" : "验证并领免费券")
    alert.addButton(withTitle:"取消")
}
alert.window.title="美团红包助手 · 本机临时授权"
alert.window.sharingType = .none
if isForm {alert.window.initialFirstResponder=entry}
alert.window.level = .normal
app.activate(ignoringOtherApps:true)
Timer.scheduledTimer(withTimeInterval:1.0,repeats:true){_ in if getppid() != parent || parent==1 {exit(3)}}
Timer.scheduledTimer(withTimeInterval:isPhone ? 575.0 : 180.0,repeats:false){_ in exit(2)}
while true{
    let a=alert.runModal()
    if a != .alertFirstButtonReturn{exit(1)}
    if mode=="challenge" {
        guard let u=URL(string:initial),NSWorkspace.shared.open(u) else{exit(68)}
        output.write(Data("open".utf8));exit(0)
    }
    if !isForm {exit(0)}
    var value=entry.stringValue.trimmingCharacters(in:.whitespacesAndNewlines).replacingOccurrences(of:" ",with:"").replacingOccurrences(of:"-",with:"")
    if isPhone && value.hasPrefix("+86"){value=String(value.dropFirst(3))}
    if value.range(of:isPhone ? "^1[3-9][0-9]{9}$" : "^[0-9]{6}$",options:.regularExpression) != nil {
        entry.stringValue=""
        output.write(Data(value.utf8));output.closeFile();value="";exit(0)
    }
    entry.stringValue="";entry.placeholderString=isPhone ? "请输入完整的11位手机号码" : "请输入6位数字验证码"
    NSSound.beep()
}
