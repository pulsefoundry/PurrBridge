// PurrBridge R1B silkscreen mark
import AppKit
let dir = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory:true)
func draw(_ pixels: Int, _ filename: String) throws {
    let bmp = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:pixels,pixelsHigh:pixels,
        bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,
        bytesPerRow:0,bitsPerPixel:0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:bmp)
    let ctx=NSGraphicsContext.current!.cgContext
    ctx.scaleBy(x:CGFloat(pixels)/1024,y:CGFloat(pixels)/1024)
    func color(_ r:CGFloat,_ g:CGFloat,_ b:CGFloat) -> NSColor {
        NSColor(srgbRed:r/255,green:g/255,blue:b/255,alpha:1)
    }
    let back=NSBezierPath(roundedRect:NSRect(x:94,y:94,width:836,height:836),xRadius:188,yRadius:188)
    color(221,222,212).setFill()
    back.fill()
    color(157,161,152).setStroke()
    back.lineWidth=5;back.stroke()
    let glass=NSBezierPath(roundedRect:NSRect(x:148,y:148,width:728,height:728),xRadius:140,yRadius:140)
    color(19,33,32).setFill()
    glass.fill()
    color(56,62,59).setStroke()
    glass.lineWidth=20;glass.stroke()
    ctx.translateBy(x:512,y:520);ctx.scaleBy(x:9.9,y:-9.9);ctx.translateBy(x:-30,y:-24)
    ctx.setStrokeColor(color(195,237,212).cgColor)
    ctx.setLineWidth(pixels<64 ? 3.4:2.7);ctx.setLineJoin(.round);ctx.setLineCap(.round)
    ctx.addLines(between:[CGPoint(x:7,y:4),CGPoint(x:18,y:10),CGPoint(x:42,y:10),
                          CGPoint(x:53,y:4),CGPoint(x:53,y:31)])
    ctx.addCurve(to:CGPoint(x:30,y:45),control1:CGPoint(x:53,y:42),control2:CGPoint(x:41,y:45))
    ctx.addCurve(to:CGPoint(x:7,y:31),control1:CGPoint(x:19,y:45),control2:CGPoint(x:7,y:42))
    ctx.closePath()
    for (x,y,u,v) in [(19,18,19,23),(41,18,41,23),(1,25,13,28),(1,34,13,32),(47,28,59,25),(47,32,59,34)] {
        ctx.move(to:CGPoint(x:x,y:y));ctx.addLine(to:CGPoint(x:u,y:v))
    }
    ctx.strokePath()
    ctx.setStrokeColor(color(195,237,212).cgColor);ctx.move(to:CGPoint(x:18,y:31))
    ctx.addQuadCurve(to:CGPoint(x:30,y:31),control:CGPoint(x:24,y:23))
    ctx.addQuadCurve(to:CGPoint(x:42,y:31),control:CGPoint(x:36,y:39))
    ctx.strokePath()
    NSGraphicsContext.restoreGraphicsState()
    try bmp.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent(filename))
}
for base in [16,32,128,256,512] {
    let name="icon_\(base)x\(base)"
    try draw(base,name+".png")
    try draw(2*base,name+"@2x.png")
}
