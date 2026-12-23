using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

namespace MoguStudio;

public partial class Studio : Window
{
    [STAThread]
    public static void Main(string[] args)
    {
        try
        {
            var app = new Application();
            var studio = new Studio();
            var band = new Graphite(studio);
            app.MainWindow = band;
            app.ShutdownMode = ShutdownMode.OnMainWindowClose;
            studio.Attach(band);
            if (args.Contains("--verify")) app.Startup += (_,_) => band.Dispatcher.InvokeAsync(async () => await studio.CheckWindows(), DispatcherPriority.ApplicationIdle);
            app.Run(band);
        }
        catch (Exception e)
        {
            MessageBox.Show(e.ToString(), "Mogu Studio • 起動エラー", MessageBoxButton.OK, MessageBoxImage.Error);
        }
    }

    Graphite? band;
    bool comparing;
    bool reduced = !SystemParameters.ClientAreaAnimation;
    internal bool Reduced => reduced;
    internal bool Playing => timer.IsEnabled;
    internal bool Stacked => LayoutChoice.SelectedIndex == 1;
    internal int Lesson => Demo.SelectedIndex;
    readonly System.Collections.Generic.Dictionary<Frame, CaptionState> states = new();
    readonly Scene[] scenes = JsonSerializer.Deserialize<Scene[]>(
        File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "demo.json")))!;
    readonly CaptionPane a = new("A"), b = new("B");
    readonly Stopwatch watch = new();
    readonly DispatcherTimer timer = new() { Interval = TimeSpan.FromMilliseconds(25) };
    readonly double[] rates = [.25, .5, 1];
    Scene Current => scenes[Demo.SelectedIndex];
    double time;
    bool internalSeek;
    int mode;

    public Studio()
    {
        InitializeComponent();
        foreach (var scene in scenes)
        foreach (var group in scene.frames.GroupBy(x => x.group))
        {
            var revisions = group.ToArray();
            foreach (var frame in revisions) states[frame] = CaptionState.From(revisions, frame);
        }
        if (Height > SystemParameters.WorkArea.Height) WindowState = WindowState.Maximized;
        HostA.Content = a;
        HostB.Content = b;
        SetA.ItemsSource = SetB.ItemsSource = StyleSet.All.Select(s => s.Name).ToArray();
        SetA.SelectedIndex = 0;
        SetB.SelectedIndex = 1;
        LayoutChoice.ItemsSource = new[] { "左右対訳", "日本語優先" };
        LayoutChoice.SelectedIndex = 0;
        Backdrop.ItemsSource = new[] { "Teams  /  会議", "PowerPoint  /  資料", "Excel  /  表", "ダークモード", "単色" };
        Backdrop.SelectedIndex = 0;
        Rate.ItemsSource = new[] { "0.25×", "0.5×", "1×" };
        Rate.SelectedIndex = 2;
        Demo.ItemsSource = new[] { "01   注文と訂正", "02   納品", "03   取引条件" };
        Demo.SelectedIndex = 0;

        foreach (var box in new[] { SetA, SetB, LayoutChoice, Backdrop })
            box.SelectionChanged += (_, _) => Render(true);
        foreach (var slider in new[] { Glass, Line, SizeControl })
            slider.ValueChanged += (_, _) => Render(true);
        Reading.Click += (_, _) => ToggleReading();
        Adjust.Click += (_, _) =>
        {
            bool open = FineTune.Visibility != Visibility.Visible;
            FineTune.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
            Adjust.Content = open ? "文字・透過度  −" : "文字・透過度  ＋";
        };
        Reset.Click += (_, _) => { SizeControl.Value = 24; Line.Value = 1.4; Glass.Value = 8; };
        Demo.SelectionChanged += (_, _) => LoadScene();
        // Drag the thumb without fighting the playback clock.
        bool resume = false;
        Seek.AddHandler(System.Windows.Controls.Primitives.Thumb.DragStartedEvent,
            new System.Windows.Controls.Primitives.DragStartedEventHandler((_, _) =>
            {
                resume = timer.IsEnabled;
                Pause();
            }));
        Seek.AddHandler(System.Windows.Controls.Primitives.Thumb.DragCompletedEvent,
            new System.Windows.Controls.Primitives.DragCompletedEventHandler((_, _) =>
            {
                if (resume && time < Current.Duration) Toggle();
            }));
        Seek.ValueChanged += (_, _) => { if (!internalSeek) Jump(Seek.Value); };
        Back.Click += (_, _) => Jump(time - 3);
        Forward.Click += (_, _) => Jump(time + 3);
        Restart.Click += (_, _) => Jump(0);
        Play.Click += (_, _) => Toggle();
        Both.Click += (_, _) => View(0);
        OnlyA.Click += (_, _) => View(1);
        OnlyB.Click += (_, _) => View(2);
        StepBack.Click += (_, _) =>
        {
            Pause();
            Jump(Current.frames.LastOrDefault(x => x.at < time)?.at ?? 0);
        };
        StepNext.Click += (_, _) =>
        {
            Pause();
            Jump(Current.frames.FirstOrDefault(x => x.at > time)?.at ?? Current.Duration);
        };
        timer.Tick += (_, _) =>
        {
            double delta = watch.Elapsed.TotalSeconds * rates[Rate.SelectedIndex];
            watch.Restart();
            var next = Scene.Advance(time, delta, Current.Duration, Loop.IsChecked == true);
            bool wrapped = next < time;
            time = next;
            if (wrapped) band?.OnLoop();
            if (time >= Current.Duration) Pause();
            Render(wrapped);
        };
        Closed += (_, _) => timer.Stop();
        ReturnBand.Click += (_,_) => ReturnToBand();
        Closing += (_,e) =>
        {
            if (comparing) { e.Cancel = true; Dispatcher.InvokeAsync(ReturnToBand); }
        };
        LoadScene();
        View(0);
    }

    internal void Attach(Graphite window)
    {
        band = window;
        band.Loaded += (_,_) => Render(true);
        band.Closed += (_,_) => { comparing = false; timer.Stop(); };
    }

    internal void Compare()
    {
        comparing = true;
        Show();
        Activate();
        band!.Hide();
        Render(true);
    }

    void ReturnToBand()
    {
        comparing = false;
        Hide();
        band!.Show();
        band.Activate();
        Render(true);
    }

    internal void SetLayout() => LayoutChoice.SelectedIndex = Stacked ? 0 : 1;
    internal void SetLesson(int index) => Demo.SelectedIndex = index;
    internal void Rewind() => Jump(time-3);
    internal void ToggleMotion() { reduced = !reduced; Render(true); }
    internal void RefreshBand() => Render(true);

    void LoadScene()
    {
        internalSeek = true;
        Seek.Maximum = Current.Duration;
        internalSeek = false;
        Jump(Current.frames[0].at);
        if (!timer.IsEnabled) Toggle();
    }

    void ToggleReading()
    {
        bool reading = Options.Visibility == Visibility.Visible;
        if (reading) Reading.Focus();
        Options.Visibility = Transport.Visibility = reading ? Visibility.Collapsed : Visibility.Visible;
        Reading.Content = reading ? "操作を表示" : "集中表示";
        Reading.ToolTip = reading ? "操作を表示" : "集中表示に切り替え";
    }

    void View(int value)
    {
        mode = value;
        TopRow.Height = new GridLength(mode == 2 ? 0 : 1, GridUnitType.Star);
        BottomRow.Height = new GridLength(mode == 1 ? 0 : 1, GridUnitType.Star);
        HostA.Visibility = mode == 2 ? Visibility.Collapsed : Visibility.Visible;
        HostB.Visibility = mode == 1 ? Visibility.Collapsed : Visibility.Visible;
        var buttons = new[] { Both, OnlyA, OnlyB };
        for (int i = 0; i < buttons.Length; i++)
        {
            buttons[i].Background = Paint.Brush(i == mode ? "#116657" : "#EDF1F0");
            buttons[i].Foreground = i == mode ? Brushes.White : Paint.Brush("#223E3B");
            buttons[i].FontWeight = i == mode ? FontWeights.SemiBold : FontWeights.Normal;
        }
        Render(true);
    }

    void Pause()
    {
        timer.Stop();
        watch.Reset();
        band?.UpdateLabels();
        Play.Content = "▶  再生";
        Clock.Text = $"{time:0.000} 秒";
    }

    internal void Toggle()
    {
        if (timer.IsEnabled) { Pause(); return; }
        if (time >= Current.Duration) Jump(0);
        watch.Restart();
        timer.Start();
        band?.UpdateLabels();
        Play.Content = "Ⅱ  一時停止";
    }

    void Jump(double at)
    {
        band?.ResetHistory();
        time = Math.Clamp(at, 0, Current.Duration);
        if (timer.IsEnabled) watch.Restart();
        Render(true);
    }

    void Render(bool reset)
    {
        internalSeek = true;
        Seek.Value = time;
        internalSeek = false;
        Clock.Text = timer.IsEnabled
            ? $"{(int)time / 60}:{(int)time % 60:00}   /   {(int)Current.Duration / 60}:{(int)Current.Duration % 60:00}"
            : $"{time:0.000} 秒";
        if (reset)
        {
            GlassLabel.Content = $"透過度  {Glass.Value:0}%";
            SizeLabel.Content = $"文字  {SizeControl.Value:0} DIP";
            LineLabel.Content = $"行間  {Line.Value:0.00}";
        }
        var frames = Current.At(time).Select(f => states[f]).ToArray();
        if (!comparing)
        {
            band?.Present(frames, time, SizeControl.Value, Line.Value, Glass.Value, reset);
            return;
        }
        void Draw(CaptionPane pane, int index) => pane.Display(frames, StyleSet.All[index],
            LayoutChoice.SelectedIndex == 1, SizeControl.Value, Line.Value,
            Backdrop.SelectedIndex, Glass.Value, reset, time, reduced);
        if (mode != 2) Draw(a, SetA.SelectedIndex);
        if (mode != 1) Draw(b, SetB.SelectedIndex);
    }
}
