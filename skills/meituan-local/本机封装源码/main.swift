import Foundation
import Security
import Darwin

umask(0o077)
signal(SIGPIPE,SIG_IGN)
let args=Array(CommandLine.arguments.dropFirst())
let gui=args.isEmpty || args==["menu"]
var transcript=[String]()
func say(_ msg:String) {
    transcript.append(msg)
    if !gui { print(msg);fflush(stdout) }
}
func state(_ obj:Object)->String { obj["state"] as? String ?? "error" }
func reason(_ obj:Object) -> LocalFailure {
    let codes:[Int:String]=[4009:"活动已结束。",4010:"美团提示今日已领，未算作新发券。",4011:"当日额度已经用完。",
        20001:"短信服务暂不可用。",20002:"已有验证码，未重复发送。",20003:"短信验证码错误或已过期。",
        20004:"手机号未注册美团。",20005:"登录已过期，需要本人重新授权。",20006:"今日短信次数已达上限。",
        20007:"当前短信额度已用尽。",20010:"需本人完成美团安全验证。",21015:"美团限流，已停止。"]
    if let n=obj["code"] as? Int,n>0,n<=99999 {
        return LocalFailure("美团返回\(n)。"+(codes[n] ?? "操作暂未确认，不自动重试。"))
    }
    if state(obj)=="expired" {return LocalFailure("美团确认登录已失效。请使用「首次授权或续期」重新验证。")}
    if state(obj)=="network" {return LocalFailure("美团服务或网络暂时不可用，已保留原授权，不自动重试。")}
    let stages=["receipt":"回执不完整。请在美团红包卡券中查看，勿重复领券。","session":"本机授权资料未通过检查。","verify":"验证码未通过核验。","remote":"未能从美团确认登录。","permission":"未确认协议，未继续操作。","date":"已临近或跨过午夜，本次已停止。","sms":"未确认发出短信。","issue":"发券结果暂未确认，请勿重复操作。","query":"暂时无法回查。","preflight":"官方工具自检失败。"]
    return LocalFailure(stages[obj["stage"] as? String ?? ""] ?? "未能完成本次操作。未自动重试。")
}
func save(_ item:Object,update:Bool) throws {
    try vault.save(try json(item),update:update)
}
func display(_ result:Object) {
    guard let total=result["total"] as? Int, 0...100 ~= total,let rows=result["rows"] as? [String] else {say("回执格式待核实。");return}
    say("权益包共\(total)张，其中标明外卖的有\(rows.count)张。")
    for line in rows where line.count<=128 && line.range(of:"[a-zA-Z@:/\\r\\n]|[0-9]{7,}",options:.regularExpression)==nil { say(line) }
    if let c=result["comparison"] as? [String:String] {
        let keys=["同一笔领取记录","总数","逐张券面","券编号及券面对应","回查","面额","使用门槛","截止日期"]
        let msg=keys.compactMap{ k in c[k].map{k+" "+$0} }.joined(separator:" · ")
        if !msg.isEmpty { say("回查结果　"+msg) }
        if let food=result["foodMatch"] as? Bool,!rows.isEmpty {
            say(food ? "外卖券面与回查一致。" : "外卖券面与回查存在差异，需在美团查看。")
        }
    }
    say("门店能否使用及实付金额，以美团结算页为准。")
}
func query(_ item:Object, _ auth:Object) throws {
    guard let date=item["receiptDay"] as? String, let ledger=item["ledger"] as? Object,!ledger.isEmpty else {
        say("本机没有可回查的发券回执。不会重新发券。"); return
    }
    let q=try runLocal(["op":"query","auth":auth,"ledger":ledger,"date":date])
    if state(q)=="noRecord" {say("未查到本机这一笔发券记录。");return}
    guard state(q)=="history" else {throw reason(q)}
    say("美团回查\(date)的领取记录，未新领。")
    display(q)
}
func execute(_ action:String) throws {
    guard ["preflight","authorize","status","claim","query","forget"].contains(action) else {
        throw LocalFailure("允许的操作为preflight、authorize、status、claim、query、forget。")
    }
    let fd=try sharedLock()
    defer {close(fd)}
    try wipeStale()
    let today=dayKey()
    if action=="preflight" {
        let result=try runLocal(["op":"preflight"])
        guard state(result)=="ready" else {throw reason(result)}
        say("自检通过。未读取钥匙串、发送短信或领券。")
        say(try marked(today) ? "北京时间\(today)已有尝试标记。" : "北京时间\(today)未发现临时尝试标记。")
        return
    }
    if action=="forget" {
        guard confirmForget() else {say("保留原授权。");return}
        try vault.remove()
        guard try vault.fetch()==nil else {throw LocalFailure("未确认本机授权已移除。")}
        say("已移除本机授权和回查记录，未改动美团账号。");return
    }
    let data=try vault.fetch()
    var item=try data.map(decode) ?? [:]
    if data != nil && (item["version"] as? Int != 1 || item["auth"] as? Object == nil) {
        throw LocalFailure("本机记录格式异常，未覆盖原授权。")
    }
    let guarded=try marked(today)
    let last=item["lastAttempt"] as? String ?? ""
    let blocked=guarded || last>=today
    var auth=item["auth"] as? Object
    if let existing=auth {
        let check=try runLocal(["op":"status","auth":existing])
        if state(check)=="verified" {
            say("已从本机钥匙串恢复授权，美团远端校验通过。")
            if action=="authorize" { say("现有登录可用，未发短信，未领券。");return }
        } else if state(check)=="expired" && action=="authorize" {
            auth=nil
        } else {throw reason(check)}
    }
    if action=="authorize" {
        let test=try runLocal(["op":"preflight"])
        guard state(test)=="ready" else {throw reason(test)}
        say("请在Mac授权窗口阅读协议并输入绑定手机号。")
        var phone=try askDigits(phone:true)
        defer {phone=""}
        let sent=try runLocal(["op":"sms","consent":true,"phone":phone])
        if state(sent)=="challenge",let link=sent["url"] as? String {try openChallenge(link)}
        else if state(sent) != "sent" {throw reason(sent)}
        guard let interim=sent["auth"] as? Object else {throw LocalFailure("短信会话未建立。")}
        say("请在本机验证窗口输入美团短信验证码。")
        var otp=try askDigits(phone:false)
        let result=try runLocal(["op":"verify","auth":interim,"phone":phone,"code":otp])
        phone="";otp=""
        guard state(result)=="verified",let a=result["auth"] as? Object else {throw reason(result)}
        item=["version":1,"auth":a,"lastAttempt":blocked ? max(today,last) : last]
        try save(item,update:data != nil)
        say("美团远端核验成功，已保存到本机钥匙串。本次只授权，未发券。")
        if blocked {say("已保留\(today)当天的防重记录。")}
        return
    }
    guard let a=auth else {throw LocalFailure("本机尚未保存授权。需要本人先验证一次。未发送短信或领券。")}
    if action=="query" {try query(item,a);return}
    if action=="status" {
        say(blocked ? "北京时间\(today)已有尝试记录，不会重复发券。" : "北京时间\(today)本机尚未尝试领券。")
        if let date=item["receiptDay"] as? String {say("最近可回查日期为\(date)。")}
        return
    }
    if blocked {
        say("北京时间\(today)已尝试过，跳过发券。")
        if item["receiptDay"] as? String == today {try query(item,a)}
        else {say("本机未保留今天的可回查回执，不推断是否到账。")}
        return
    }
    guard action=="claim" else {throw LocalFailure("操作不在许可范围。")}
    try reserve(today)
    item["lastAttempt"]=today
    try save(item,update:true)
    say("已保留\(today)防重记录，仅向美团请求一次免费权益包。")
    let out=try runLocal(["op":"issue","auth":a,"date":today,"reserved":true,"ledger":item["ledger"] as? Object ?? [:]])
    guard ["issued","repeat"].contains(state(out)) else {throw reason(out)}
    say(state(out)=="issued" ? "美团返回本次发券回执。" : "美团返回既有回执，不计为新增。")
    display(out)
    if let ledger=out["ledger"] as? Object,!ledger.isEmpty {
        item["receiptDay"]=today; item["ledger"]=ledger
        try save(item,update:true)
        say("已保存本次回查所需记录。")
    } else {say("缺少可复查记录，已保留防重标记。")}
}
do {
    if args.count>1 {throw LocalFailure("请只指定一个操作，不接受账号或凭证参数。")}
    let action=gui ? chooseAction() : args[0]
    if action != "cancel" {
        try execute(action)
        if gui {notifyLocal("美团免费领券",transcript.joined(separator:"\n"))}
    }
} catch {
    let text=(error as? LocalFailure)?.kind ?? "本机校验未完成。为防重复，未自动重试。"
    say(text)
    if gui {notifyLocal("美团免费领券 · 未完成",transcript.joined(separator:"\n"))}
    exit(1)
}
