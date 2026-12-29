import Foundation
import Security

struct LocalFailure: Error {
    let kind:String
    init(_ detail:String) { self.kind = detail }
}
struct Vault {
    let service:String
    let account:String
    init(_ service: String, account:String="only-user") {
        self.service=service
        self.account=account
    }
    var query:[String:Any] {
        [kSecClass as String:kSecClassGenericPassword, kSecAttrService as String:service,
         kSecAttrAccount as String:account, kSecAttrSynchronizable as String:false]
    }
    func fetch() throws -> Data? {
        var q=query
        q[kSecReturnData as String]=true
        q[kSecMatchLimit as String]=kSecMatchLimitOne
        var out: CFTypeRef?
        let rc=SecItemCopyMatching(q as CFDictionary,&out)
        if rc==errSecItemNotFound {return nil}
        guard rc==errSecSuccess,let contents=out as? Data else {throw LocalFailure("钥匙串读取失败（\(rc)）。")}
        return contents
    }
    func save(_ data:Data,update:Bool) throws {
        var values:[String:Any]=[kSecValueData as String:data]
        let rc:OSStatus
        if update {
            rc=SecItemUpdate(query as CFDictionary,values as CFDictionary)
        } else {
            values[kSecAttrLabel as String]="美团红包助手 · 本机授权"
            values.merge(query){_,new in new}
            rc=SecItemAdd(values as CFDictionary,nil)
        }
        guard rc==errSecSuccess else {throw LocalFailure("钥匙串保存失败（\(rc)）。")}
        guard try fetch()==data else {throw LocalFailure("无法确认钥匙串写入。")}
    }
    func remove() throws {
        let rc=SecItemDelete(query as CFDictionary)
        guard rc==errSecSuccess || rc==errSecItemNotFound else {throw LocalFailure("解除授权失败（\(rc)）。")}
    }
}
