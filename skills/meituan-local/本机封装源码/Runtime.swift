import Foundation
import CryptoKit
import Darwin

typealias Object=[String:Any]
let fm=FileManager.default
let runtimeId="org.waimaiassistant.coupon.local.v1"
let vault=Vault(runtimeId)
let python=buildInterpreter
func osTemporary() throws -> URL {
    var bytes=[CChar](repeating:0,count:4096)
    let count=confstr(_CS_DARWIN_USER_TEMP_DIR,&bytes,bytes.count)
    guard count>1,count<bytes.count else {throw LocalFailure("系统临时目录不可用。")}
    return URL(fileURLWithPath:String(cString:bytes),isDirectory:true)
}
func dayKey(_ now:Date=Date()) -> String {
    let d=DateFormatter(); d.locale=Locale(identifier:"en_US_POSIX")
    d.timeZone=TimeZone(secondsFromGMT:28800); d.dateFormat="yyyyMMdd"
    return d.string(from:now)
}
func markURL(_ day:String) throws -> URL {
    try osTemporary().appendingPathComponent("waimai-meituan-claim-"+day+".date")
}
func marked(_ day:String) throws -> Bool {
    fm.fileExists(atPath:try markURL(day).path)
}
func reserve(_ day:String) throws {
    guard day==dayKey(),day==dayKey(Date().addingTimeInterval(60)) else {throw LocalFailure("临近北京时间零点，已停止领取，避免跨天重复。")}
    let path=try markURL(day)
    let fd=open(path.path,O_CREAT|O_WRONLY|O_EXCL|O_NOFOLLOW,0o600)
    guard fd>=0 else {throw LocalFailure("已尝试过或无法写入当日标记，停止领取。")}
    let file=FileHandle(fileDescriptor:fd,closeOnDealloc:true)
    try file.write(contentsOf:Data((day+"\n").utf8))
    try file.synchronize()
    try file.close()
}
func sharedLock() throws -> Int32 {
    let path=try osTemporary().appendingPathComponent(runtimeId+".lock")
    let fd=open(path.path,O_CREAT|O_RDWR|O_NOFOLLOW|O_CLOEXEC,0o600)
    guard fd >= 0 else {throw LocalFailure("无法获取本机运行锁，未操作账号。")}
    guard flock(fd,LOCK_EX|LOCK_NB)==0 else {close(fd);throw LocalFailure("本机已有领券或验证窗口，请勿重复打开。")}
    return fd
}
func decode(_ data:Data) throws -> Object {
    guard let obj=try JSONSerialization.jsonObject(with:data) as? Object else {throw LocalFailure("本机记录格式有误。")}
    return obj
}
func json(_ obj:Object) throws -> Data {
    return try JSONSerialization.data(withJSONObject:obj,options:[.sortedKeys])
}
func wipeStale() throws {
    let dir=try osTemporary()
    for f in try fm.contentsOfDirectory(at:dir,includingPropertiesForKeys:nil)
      where f.lastPathComponent.range(of:"^"+runtimeId.replacingOccurrences(of:".",with:"\\.")+"-[A-F0-9-]{36}$",options:.regularExpression) != nil {
        // Only after taking our exclusive lock. Never follow links or remove other app data.
        if let meta=try? fm.attributesOfItem(atPath:f.path),meta[.type] as? FileAttributeType == .typeDirectory,
           (meta[.ownerAccountID] as? NSNumber)?.uint32Value==getuid(),
           (try? Data(contentsOf:f.appendingPathComponent(".managed"))) == Data(runtimeId.utf8) {
            try fm.removeItem(at:f)
        }
    }
}
func runLocal(_ request:Object) throws -> Object {
    guard let binary=try? Data(contentsOf:URL(fileURLWithPath:python)),
          SHA256.hash(data:binary).map({String(format:"%02x",$0)}).joined()==pythonDigest else {
        throw LocalFailure("本机Python已变更。请先核验运行环境，再使用已有授权。")
    }
    guard let archive=Data(base64Encoded:embeddedPayload,options:.ignoreUnknownCharacters),
          SHA256.hash(data:archive).map({String(format:"%02x",$0)}).joined()==archiveDigest else {
        throw LocalFailure("程序资源校验失败。")
    }
    let dir=try osTemporary().appendingPathComponent(runtimeId+"-"+UUID().uuidString,isDirectory:true)
    guard mkdir(dir.path,0o700)==0 else {throw LocalFailure("未能创建私有临时目录。")}
    var cleaned=false
    defer { if !cleaned {try? fm.removeItem(at:dir)} }
    try Data(runtimeId.utf8).write(to:dir.appendingPathComponent(".managed"),options:.withoutOverwriting)
    try archive.write(to:dir.appendingPathComponent("tools.zip"),options:.withoutOverwriting)
    let job=Process()
    job.executableURL=URL(fileURLWithPath:python)
    job.currentDirectoryURL=dir
    job.environment=["HOME":dir.path,"TMPDIR":dir.path,"PATH":"/usr/bin:/bin:/usr/sbin:/sbin",
        "LANG":"en_US.UTF-8","TZ":"Asia/Shanghai","PYTHONDONTWRITEBYTECODE":"1","PYTHONNOUSERSITE":"1",
        "SKILL_CACHE_WORKSPACE":dir.appendingPathComponent("cache").path,"SKILL_CACHE_PYTHON":python]
    job.arguments=["-ISB","-c",#"""
import json,sys,os,zipfile,runpy
os.umask(0o077)
with zipfile.ZipFile("tools.zip") as z: z.extractall()
sys.path.insert(0,os.getcwd())
runpy.run_path("bridge.py",run_name="__main__")
"""#]
    let input=Pipe(),output=Pipe()
    job.standardInput=input;job.standardOutput=output;job.standardError=FileHandle.nullDevice
    let packet=try json(request)
    try job.run()
    let watchdog=DispatchWorkItem{ if job.isRunning { job.terminate() } }
    DispatchQueue.global().asyncAfter(deadline:.now()+120,execute:watchdog)
    defer {watchdog.cancel()}
    do {try input.fileHandleForWriting.write(contentsOf:packet);try input.fileHandleForWriting.close()}
    catch {try? input.fileHandleForWriting.close(); if job.isRunning {job.terminate()};job.waitUntilExit();throw LocalFailure("本机安全传输中断。")}
    let out=output.fileHandleForReading.readDataToEndOfFile()
    job.waitUntilExit()
    do {try fm.removeItem(at:dir);cleaned=true}
    catch {throw LocalFailure("临时缓存清理失败，请运行一次自检。")}
    guard job.terminationStatus==0,out.count<=65536,let result=try? decode(out) else {throw LocalFailure("本机服务未正常返回，请勿重复领券。")}
    return result
}
