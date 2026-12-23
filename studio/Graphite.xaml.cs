using System;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Threading;

namespace MoguStudio;

public partial class Graphite : Window
{
    readonly Studio studio;
    readonly CaptionPane pane = new("Graphite");
    readonly DispatcherTimer idle = new() { Interval = TimeSpan.FromSeconds(3) };
    readonly string settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "Mogu", "Graphite", "size.txt");
    BandSize size;
    bool expanded, menuOpen, holdingPreviousLoop;

    public Graphite(Studio studio)
    {
        this.studio = studio;
        InitializeComponent();
        Captions.Content = pane;
        try { size = BandGeometry.Parse(File.ReadAllText(settings).Trim()); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { size = BandSize.Standard; }
        Fit(true);
        pane.ReadingChanged += reading =>
        {
            Latest.Visibility = reading ? Visibility.Visible : Visibility.Collapsed;
            if (!reading && holdingPreviousLoop)
            {
                holdingPreviousLoop = false;
                Dispatcher.InvokeAsync(studio.RefreshBand);
            }
        };
        Latest.Click += (_,_) => ResumeLatest();
        Compare.Click += (_,_) => studio.Compare();
        Previous.Click += (_,_) => studio.Rewind();
        Play.Click += (_,_) => { studio.Toggle(); UpdateLabels(); };
        Layout.Click += (_,_) => studio.SetLayout();
        Sizes.Click += (_,_) => OpenMenu(Sizes, true);
        More.Click += (_,_) => OpenMenu(More, false);
        Exit.Click += (_,_) => Close();
        Expand.Click += (_,_) => ToggleHeight();
        Bar.MouseLeftButtonDown += (_,e) =>
        {
            if (e.LeftButton == MouseButtonState.Pressed) DragMove();
        };
        MouseMove += (_,_) => Reveal();
        idle.Tick += (_,_) =>
        {
            if (menuOpen || Tools.IsKeyboardFocusWithin || Tools.IsMouseOver) return;
            idle.Stop();
            Tools.Visibility = Visibility.Hidden;
        };
        Closed += (_,_) => idle.Stop();
        DpiChanged += (_,_) => Dispatcher.InvokeAsync(() => Fit(false));
        Loaded += (_,_) => Reveal();
    }

    void Fit(bool initial)
    {
        var area = SystemParameters.WorkArea;
        var dims = BandGeometry.Fit(size, expanded, area.Width, area.Height);
        double x = initial ? area.Left + area.Width / 2 : Left + Width/2;
        double bottom = initial ? area.Bottom - 16 : Top + Height;
        Width = dims.Width;
        Height = dims.Height;
        Left = Math.Clamp(x - Width/2, area.Left, area.Right - Width);
        Top = Math.Clamp(bottom - Height, area.Top, area.Bottom - Height);
        Sizes.Content = size + " ▾";
        Expand.Content = expanded ? "縮小" : "拡張";
        Tools.Visibility = Width < 870 ? Visibility.Collapsed : Visibility.Visible;
    }

    void Choose(BandSize value)
    {
        size = value;
        expanded = false;
        Fit(false);
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(settings)!);
            File.WriteAllText(settings, value.ToString());
            Sizes.ToolTip = "表示サイズ";
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            Sizes.ToolTip = "サイズを保存できませんでした。今回は選択したサイズを使います。";
        }
    }

    void ToggleHeight()
    {
        expanded = !expanded;
        Fit(false);
        Reveal();
    }

    void Reveal()
    {
        if (Width >= 870) Tools.Visibility = Visibility.Visible;
        idle.Stop();
        idle.Start();
    }

    void OpenMenu(Button button, bool sizesOnly)
    {
        var menu = new ContextMenu { PlacementTarget = button, Placement = PlacementMode.Top };
        void Add(string name, Action action, bool selected = false)
        {
            var option = new MenuItem { Header = name, IsChecked = selected };
            option.Click += (_,_) => action();
            menu.Items.Add(option);
        }
        foreach (var value in Enum.GetValues<BandSize>())
            Add(value.ToString(), () => Choose(value), size == value);
        if (!sizesOnly)
        {
            menu.Items.Add(new Separator());
            Add(studio.Playing ? "一時停止" : "再生", studio.Toggle);
            Add("3秒戻る", studio.Rewind);
            string[] names = ["注文と訂正", "納品", "取引条件"];
            for (int i = 0; i < names.Length; i++)
            {
                int n = i;
                Add("デモ  ·  "+names[n], () => studio.SetLesson(n), studio.Lesson == n);
            }
            menu.Items.Add(new Separator());
            Add(studio.Stacked ? "左右対訳に変更" : "日本語優先に変更", studio.SetLayout);
            Add("動きを抑える", studio.ToggleMotion, studio.Reduced);
            Add("常に手前に表示", () => Topmost = !Topmost, Topmost);
            Add("比較・設定", studio.Compare);
            Add("終了", Close);
        }
        menuOpen = true;
        menu.Closed += (_,_) => { menuOpen = false; Dispatcher.InvokeAsync(UpdateLabels); };
        menu.IsOpen = true;
    }

    void ResumeLatest()
    {
        ResetHistory();
        studio.RefreshBand();
    }

    internal void ResetHistory()
    {
        holdingPreviousLoop = false;
        pane.Follow();
    }

    internal void OnLoop()
    {
        // An old row number must not start showing text from the next replay.
        holdingPreviousLoop = pane.Reading;
    }

    internal void UpdateLabels()
    {
        Play.Content = studio.Playing ? "一時停止" : "▶  再生";
        Layout.Content = studio.Stacked ? "日本語優先" : "左右対訳";
        State.Text = "デモ   /   " + (studio.Lesson switch { 0 => "注文と訂正", 1 => "納品", _ => "取引条件" })
            + (studio.Playing ? "" : "   一時停止");
    }

    internal void Present(CaptionState[] items, double now, double fontSize, double spacing, double glass, bool reset)
    {
        if (reset) UpdateLabels();
        if (reset) Shell.Background = Paint.Brush("#191B21", 1 - Math.Min(glass, 18)/100);
        if (holdingPreviousLoop) return;
        pane.Display(items, StyleSet.All[1], studio.Stacked, fontSize, spacing, 0, 0, reset, now, studio.Reduced);
    }
}
