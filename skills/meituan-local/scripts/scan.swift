// Only explicitly supplied local images, only the price next to 提交订单.
// No network and no image/text export. An OCR result always requires visual confirmation.
import Foundation
import Vision
import ImageIO
import CoreGraphics
import UniformTypeIdentifiers

struct Reading {
    let x: Double
    let y: Double   // distance from the lower edge in the original upright image
    let text: String
    let confidence: Float
}
func normalize(_ text:String) -> String {
    return text.precomposedStringWithCompatibilityMapping.replacingOccurrences(of:" ",with:"")
}
func parse(_ inputs:[Reading]) -> Int? {
    let bottom=inputs.filter { $0.y <= 0.27 && $0.y >= 0 && $0.confidence >= 0.5 }
    let anchors=bottom.filter { $0.x > 0.54 && normalize($0.text)=="提交订单" }
    guard anchors.count==1 else {return nil}
    let a=anchors[0]
    let items=bottom.filter{ $0.x<a.x-0.09 && abs($0.y-a.y)<=0.032 }.sorted{$0.x<$1.x}
    guard items.count <= 7 else { return nil }
    var amounts=Set<Int>()
    let allowed=try! NSRegularExpression(pattern:"^(合计|应付|总计|实付)[:：]?[¥￥]?([0-9]{1,4})(?:[.]([0-9]{1,2}))?$")
    for i in items.indices {
        var s=""
        for j in i..<min(items.count,i+3) {
            let v=normalize(items[j].text)
            if j>i && (items[j].x-items[j-1].x>0.23 || abs(items[j].y-items[i].y)>0.015){break}
            s+=v
            let ns=s as NSString
            guard let m=allowed.firstMatch(in:s,range:NSRange(location:0,length:ns.length)),
                let n=Int(ns.substring(with:m.range(at:2))) else {continue}
            let parts=m.range(at:3)
            var dec=0
            if parts.location != NSNotFound {
                let digits=ns.substring(with:parts)
                guard let d=Int(digits) else {return nil}
                dec=digits.count==1 ? d*10:d
            }
            amounts.insert(n*100+dec)
        }
    }
    return amounts.count==1 ? amounts.first:nil
}
func read(_ file:String) -> Int? {
    let url=URL(fileURLWithPath:file)
    guard file.hasPrefix("/"), !file.hasPrefix("/Volumes/"), !file.contains("/../"),
          let attrs=try? FileManager.default.attributesOfItem(atPath:file),
          (attrs[.type] as? FileAttributeType) == .typeRegular,
          let n=attrs[.size] as? NSNumber, n.intValue>0, n.intValue<30_000_000,
          let src=CGImageSourceCreateWithURL(url as CFURL,nil), CGImageSourceGetCount(src)==1,
          let type=CGImageSourceGetType(src) as String?, ["public.png","public.jpeg","public.heic"].contains(type),
          let prop=CGImageSourceCopyPropertiesAtIndex(src,0,nil) as? [CFString:Any],
          let w=prop[kCGImagePropertyPixelWidth] as? Int, let h=prop[kCGImagePropertyPixelHeight] as? Int,
          (300...8000).contains(w),(400...12000).contains(h),w*h<=32000000,
          (prop[kCGImagePropertyOrientation] as? Int ?? 1) == 1,
          let original=CGImageSourceCreateImageAtIndex(src,0,nil) else {return nil}
    return recognize(original)
}
func recognize(_ original: CGImage) -> Int? {
    let h=original.height, w=original.width
    let lower=Int(Double(h)*0.3)
    guard let stripe=original.cropping(to:CGRect(x:0,y:h-lower,width:w,height:lower)) else{return nil}
    let req=VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection=false
    req.recognitionLanguages=["zh-Hans","en-US"]
    do {
        try VNImageRequestHandler(cgImage:stripe,options:[:]).perform([req])
        let list=(req.results ?? []).compactMap{ o -> Reading? in
            guard let line=o.topCandidates(1).first else {return nil}
            let box=o.boundingBox
            return Reading(x:box.midX,y:box.midY*Double(lower)/Double(h),text:line.string,confidence:line.confidence)
        }
        return parse(list)
    }catch{return nil}
}
let args=Array(CommandLine.arguments.dropFirst())
guard args.count>0 && args.count<=10 else {
    print("仅接受用户主动提供的1至10张本机图片的绝对路径。请先遮去个人信息，保留底部金额和「提交订单」。")
    exit(2)
}
for (i,input) in args.enumerated(){
    autoreleasepool {
        if let price=read(input) {
            print(String(format:"第%d张　候选应付 ¥%d.%02d　请对照原图确认",i+1,price/100,price%100))
        }else{
            print("第\(i+1)张　未可靠识别应付，不参与比较。")
        }
    }
}
