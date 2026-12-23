using System;
using System.Globalization;
using System.Windows;
using System.Windows.Media;

namespace MoguStudio;

// Offline mock meeting surfaces, drawn separately so both panes use the same coordinates.
class BackdropArt : FrameworkElement
{
    public int Scene { get; set; }
    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth, h = ActualHeight;
        if (w < 1 || h < 1) return;
        dc.PushClip(new RectangleGeometry(new Rect(0,0,w,h)));
        void Box(double x,double y,double width,double height,string color) =>
            dc.DrawRectangle(Paint.Brush(color),null,new Rect(x,y,width,height));
        void Text(string value,double x,double y,double size,string color) =>
            dc.DrawText(new FormattedText(value,CultureInfo.InvariantCulture,FlowDirection.LeftToRight,
                new Typeface("Segoe UI"),size,Paint.Brush(color),VisualTreeHelper.GetDpi(this).PixelsPerDip),new Point(x,y));
        switch (Scene)
        {
            case 0:
                Box(0,0,w,h,"#202333");
                string[] colors = ["#78948E","#BF846C","#776197","#557593","#BC9746","#7C878F"];
                string[] names = ["Morgan","Ken","Avery","Emma","Alex","Sora"];
                for(int i=0;i<6;i++)
                {
                    double x = i%3*w/3, y = i/3*h/2, r = Math.Min(h/7,w/14);
                    Box(x+2,y+2,Math.Max(0,w/3-4),Math.Max(0,h/2-4),i%2==0?"#35384A":"#292D39");
                    dc.DrawEllipse(Paint.Brush(colors[i]),null,new Point(x+w/6,y+h/4),r,r);
                    Text(names[i][..1],x+w/6-r*.32,y+h/4-r*.62,r*.92,"White");
                    Text(names[i],x+12,y+h/2-25,13,"White");
                }
                break;
            case 1:
                Box(0,0,w,h,"White");
                Text("Weekly shipments",w*.07,14,28,"#243B51");
                for (int i=0;i<7;i++)
                {
                    double top = h*(.75 - ((i*3)%7)*.065);
                    Box(w*(.07+i*.12),top,w*.08,h*.88-top,i==5?"#E18543":"#247EB8");
                    Text("W"+(i+1),w*(.08+i*.12),h*.89,14,"#264259");
                }
                break;
            case 2:
                Box(0,0,w,h,"#D5DEDB");
                for (int i=0;i<w/118;i++)
                for (int j=0;j<h/30;j++)
                {
                    Box(i*118,j*30,117,29,j==0?"#187454":j%2==0?"#ECF6F1":"White");
                    Text(j==0?"Order "+(i+1):(1240+i*287+j*19).ToString("N2",CultureInfo.InvariantCulture),
                         i*118+15,j*30+4,14,j==0?"White":"#21383F");
                }
                break;
            case 3:
                Box(0,0,w,h,"#12161C");
                Box(0,0,w*.22,h,"#202731");
                Text("Projects",22,14,22,"#B9C9DC");
                Text("Quarterly review",w*.26,14,25,"#D0D5E6");
                for (int j=0;j<(h-60)/32;j++)
                {
                    Text("Meeting notes   "+(j+1),22,60+j*32,15,"#9EB2CC");
                    Box(w*.26,64+j*32,w*(.56-.12*(j%3)),9,"#485467");
                }
                break;
            default: Box(0,0,w,h,"#8897A4"); break;
        }
        dc.Pop();
    }
}
