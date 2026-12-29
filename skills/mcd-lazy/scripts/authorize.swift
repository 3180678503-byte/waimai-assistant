import AppKit
import Foundation

// This helper never writes a credential to stdout, stderr, disk or the pasteboard.
guard CommandLine.arguments.count == 2, let fd = Int32(CommandLine.arguments[1]), fd > 2 else { exit(64) }

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let mainMenu = NSMenu()
let editEntry = NSMenuItem()
mainMenu.addItem(editEntry)
let edit = NSMenu(title: "编辑")
edit.addItem(withTitle:"粘贴", action:#selector(NSText.paste(_:)),keyEquivalent:"v")
edit.addItem(withTitle:"全选", action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
editEntry.submenu = edit
app.mainMenu = mainMenu
let dialog = NSAlert()
dialog.alertStyle = .informational
dialog.messageText = "麦当劳 · 本次领券与试算"
dialog.informativeText = """
请粘贴从 open.mcd.cn/mcp 控制台复制的 MCP Token。
仅在本机内存中使用，凭证只发往 https://mcp.mcd.cn，不写入文件或聊天。

本次允许查券、领麦麦省全部可免费领取的券、查询已有配送地址和门店、试算含费价格。不会创建订单、支付、兑换积分、开卡或改地址。随时可取消。
"""
let entry = NSSecureTextField(frame:NSRect(x:0,y:0,width:415,height:32))
entry.placeholderString = "粘贴 MCP Token，不要输入手机号、验证码或密码"
entry.cell?.usesSingleLineMode = true
entry.font = NSFont.systemFont(ofSize:14)
entry.focusRingType = .default
dialog.accessoryView = entry
dialog.addButton(withTitle:"本次授权")
dialog.addButton(withTitle:"取消")
dialog.window.title = "外卖助手 · 本机临时授权"
dialog.window.initialFirstResponder = entry
dialog.window.level = .normal
app.activate(ignoringOtherApps:true)
let status = dialog.runModal()
if status == .alertFirstButtonReturn {
    var value = entry.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    entry.stringValue = ""
    if value.lowercased().hasPrefix("bearer ") { value=String(value.dropFirst(7)).trimmingCharacters(in:.whitespacesAndNewlines) }
    guard (18...8192).contains(value.utf8.count), value.allSatisfy({$0.isASCII && !$0.isWhitespace}), !value.contains("://") else {exit(65)}
    let file=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
    file.write(Data(value.utf8))
    value = ""
    file.closeFile()
    exit(0)
}
exit(1)
