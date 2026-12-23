using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Media.Effects;

namespace MoguStudio;

static class Paint
{
    public static SolidColorBrush Brush(string hex, double opacity = 1)
    {
        var brush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(hex)) { Opacity = opacity };
        brush.Freeze();
        return brush;
    }
}

enum Motion { Instant, Highlight, Glide, Focus, Fade }

record StyleSet(string Name, string English, string Japanese, string Surface, string Ink,
    string Accent, string Warning, Motion Move)
{
    public static readonly StyleSet[] All =
    [
        new("Midnight","Google Sans","Noto Sans JP","#040F1A","#FFFFFF","#77F2D6","#FFDC58",Motion.Instant),
        new("Graphite","Inter","BIZ UDPGothic","#191B21","#FAF9F3","#9ADFFF","#FFD198",Motion.Highlight),
        new("Mist","Manrope","Zen Kaku Gothic New","#F2F6FA","#102740","#174DA9","#923117",Motion.Glide),
        new("Forest","DM Sans","Zen Maru Gothic","#0F3531","#FFFDF1","#F6D797","#FFBC99",Motion.Focus),
        new("Paper","Lora","Noto Serif JP","#FFF9EA","#292924","#125C42","#95332C",Motion.Fade)
    ];

    static readonly ICollection<FontFamily> families = Fonts.GetFontFamilies(
        new Uri(AppContext.BaseDirectory), "./fonts/");

    public static FontFamily Family(string name) => families.FirstOrDefault(f =>
        f.FamilyNames.Values.Any(v => v == name || v.StartsWith(name + " ", StringComparison.OrdinalIgnoreCase))
        || f.Source.Contains("#" + name, StringComparison.OrdinalIgnoreCase))
        ?? throw new InvalidOperationException("フォントが見つかりません。ZIPをすべて展開してください。 " + name);
}

class CaptionPane : DockPanel
{
    readonly TextBlock heading = new() { FontSize = 13, FontWeight = FontWeights.SemiBold,
        Foreground = Paint.Brush("#445C56"), Margin = new Thickness(1,9,1,6) };
    readonly BackdropArt art = new();
    readonly StackPanel history = new();
    readonly ScrollViewer scroll = new() { HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled };
    readonly string id;
    readonly Dictionary<int, CaptionRow> rows = new();
    readonly System.Windows.Threading.DispatcherTimer glide = new() { Interval = TimeSpan.FromMilliseconds(15) };
    readonly System.Diagnostics.Stopwatch elapsed = new();
    double origin, destination;
    bool reduce, queued;
    (int Group, double Inset)? anchor;
    public event Action<bool>? ReadingChanged;
    public bool Reading => anchor.HasValue;
    readonly bool band;

    public CaptionPane(string id)
    {
        this.id = id;
        band = id == "Graphite";
        scroll.Content = history;
        if (band)
        {
            scroll.VerticalScrollBarVisibility = ScrollBarVisibility.Hidden;
            Children.Add(scroll);
        }
        else
        {
            SetDock(heading, Dock.Top);
            Children.Add(heading);
            scroll.VerticalScrollBarVisibility = ScrollBarVisibility.Auto;
            scroll.Padding = new Thickness(0,8,0,10);
            var viewport = new Grid { Children = { art, scroll } };
            viewport.SizeChanged += (_, args) =>
                viewport.Clip = new RectangleGeometry(new Rect(args.NewSize), 10, 10);
            Children.Add(viewport);
        }
        glide.Tick += (_,_) =>
        {
            double t = Math.Min(1, elapsed.Elapsed.TotalMilliseconds / 145);
            scroll.ScrollToVerticalOffset(destination + (origin - destination) * Math.Pow(1-t,3));
            if (t >= 1) glide.Stop();
        };
        scroll.SizeChanged += (_,_) => Align(false);
        scroll.PreviewMouseWheel += (_,e) =>
        {
            if (!band) return;
            Move(-e.Delta * .55);
            e.Handled = true;
        };
        Unloaded += (_,_) => glide.Stop();
    }

    public void Move(double delta)
    {
        glide.Stop();
        double y = Math.Clamp(scroll.VerticalOffset + delta, 0, scroll.ScrollableHeight);
        if (y >= scroll.ScrollableHeight) { Follow(); return; }
        foreach (var (group,row) in rows)
        {
            double top = row.TranslatePoint(new Point(), history).Y;
            if (top + row.ActualHeight <= y) continue;
            anchor = (group, y-top);
            ReadingChanged?.Invoke(true);
            scroll.ScrollToVerticalOffset(y);
            break;
        }
    }

    public void Follow()
    {
        anchor = null;
        ReadingChanged?.Invoke(false);
        Align(false);
    }

    // Resolve the anchor after WPF has measured wraps at the new width.
    void Align(bool animate)
    {
        if (queued) return;
        queued = true;
        Dispatcher.InvokeAsync(() =>
        {
            queued = false;
            glide.Stop();
            if (!IsVisible) return;
            scroll.UpdateLayout();
            if (anchor is { } pos && rows.TryGetValue(pos.Group, out var row))
            {
                scroll.ScrollToVerticalOffset(row.TranslatePoint(new Point(),history).Y +
                    Math.Min(pos.Inset, Math.Max(0, row.ActualHeight-1)));
                return;
            }
            origin = scroll.VerticalOffset;
            destination = scroll.ScrollableHeight;
            if (!animate || reduce || !band || destination <= origin || destination-origin > scroll.ViewportHeight)
                scroll.ScrollToVerticalOffset(destination);
            else { elapsed.Restart(); glide.Start(); }
        }, System.Windows.Threading.DispatcherPriority.Loaded);
    }

    public void Display(CaptionState[] items, StyleSet style, bool stacked, double size, double spacing,
        int backdrop, double transparency, bool reset, double time, bool reduced)
    {
        reduce = reduced;
        if (reset)
        {
            glide.Stop();
            if (!band)
            {
                heading.Text = $"{id}    {style.Name}";
                heading.ToolTip = $"{style.Japanese}  /  {style.English}    ·    {style.Move}";
                art.Scene = backdrop;
                art.InvalidateVisual();
                scroll.Background = Paint.Brush(style.Surface, 1 - transparency / 100);
            }
            history.Children.Clear();
            rows.Clear();
        }
        bool changed = reset;
        foreach (var item in items)
        {
            int group = item.Current.group;
            if (!rows.TryGetValue(group, out var row))
            {
                row = new CaptionRow(style, stacked, size, spacing, band);
                history.Children.Add(row);
                rows.Add(group, row);
            }
            changed |= row.Apply(item, time, group == items[^1].Current.group, items[^1].Started, reduced);
        }
        if (changed) Align(!reset);
    }
}

class CaptionRow : Border
{
    readonly TextBlock en, ja, note;
    readonly StyleSet style;
    readonly TranslateTransform shift = new();
    readonly List<(SolidColorBrush Brush, Revision Source)> flashes = new();
    Frame? shown;
    readonly bool graphite;

    public CaptionRow(StyleSet style, bool stacked, double size, double spacing, bool band)
    {
        this.style = style;
        graphite = style.Move == Motion.Highlight;
        RenderTransform = shift;
        BorderBrush = Paint.Brush(style.Ink, .09);
        BorderThickness = new Thickness(0,0,0,1);
        Padding = graphite ? new Thickness(18,band ? 5 : 10,18,band ? 5 : 10) : new Thickness(24,10,24,11);
        TextBlock Body(string family, double scale)
        {
            var text = new TextBlock { FontFamily = StyleSet.Family(family), FontSize = size * scale,
                Foreground = Paint.Brush(style.Ink), TextWrapping = TextWrapping.Wrap,
                LineHeight = size * scale * spacing, LineStackingStrategy = LineStackingStrategy.BlockLineHeight };
            if (style.Move == Motion.Instant)
                text.Effect = new DropShadowEffect { Color = Colors.Black, ShadowDepth = 1, BlurRadius = 3, Opacity = .7 };
            return text;
        }
        en = Body(style.English, stacked ? (graphite ? 19.0/24 : .76) : 1);
        ja = Body(style.Japanese, 1);
        note = new TextBlock { FontSize = 14, TextWrapping = TextWrapping.Wrap, FontWeight = FontWeights.SemiBold,
            Margin = new Thickness(0,3,0,0) };
        if (stacked)
        {
            en.Opacity = graphite ? 1 : .84;
            en.Margin = new Thickness(0,2,0,0);
            Child = new StackPanel { Children = { ja, en, note } };
        }
        else
        {
            var grid = new Grid();
            grid.ColumnDefinitions.Add(new ColumnDefinition());
            grid.ColumnDefinitions.Add(new ColumnDefinition());
            en.Margin = new Thickness(0,0,12,0);
            ja.Margin = new Thickness(12,0,0,0);
            Grid.SetColumn(ja,1);
            grid.Children.Add(en);
            grid.Children.Add(ja);
            Child = new StackPanel { Children = { grid, note } };
        }
    }

    void Write(TextBlock block, Revision source, bool highlight)
    {
        block.Inlines.Clear();
        if (!highlight || !source.IsReplacement)
        {
            block.Text = source.Text;
            return;
        }
        var (before, change, after) = Scene.Diff(source.Previous, source.Text);
        var brush = new SolidColorBrush(Paint.Brush(style.Accent).Color);
        flashes.Add((brush, source));
        block.Inlines.Add(new Run(before));
        block.Inlines.Add(new Run(change) { Background = brush });
        block.Inlines.Add(new Run(after));
    }

    public bool Apply(CaptionState item, double now, bool latest, double lastStart, bool reduced)
    {
        var f = item.Current;
        bool changed = !ReferenceEquals(f, shown);
        if (changed)
        {
            shown = f;
            flashes.Clear();
            if (graphite)
            {
                en.Foreground = Paint.Brush(item.Warning ? "#FFFFFF" : "#C9CFD7");
                ja.Foreground = Paint.Brush(item.Warning ? "#C9CFD7" : style.Ink);
            }
            Write(en, item.English, graphite && !reduced);
            Write(ja, item.Japanese, graphite && !reduced && item.HighlightJapanese);
            note.Foreground = Paint.Brush(item.Warning ? style.Warning : style.Accent);
            note.Text = item.Label;
            note.Visibility = note.Text.Length == 0 ? Visibility.Collapsed : Visibility.Visible;
        }
        if (reduced) return changed;
        double Remaining(double start, double seconds) =>
            Math.Pow(Math.Clamp(1 - (now - start) / seconds, 0, 1), 2);
        switch (style.Move)
        {
            case Motion.Highlight:
                foreach (var flash in flashes) flash.Brush.Opacity = flash.Source.Tint(now);
                break;
            case Motion.Fade: Opacity = 1 - .36 * Remaining(item.Started,.24); break;
            case Motion.Glide: shift.Y = 9 * Remaining(item.Started,.22); break;
            case Motion.Focus:
                Opacity = latest || item.Warning ? 1 : .72 + .28 * Remaining(lastStart,.32);
                break;
        }
        return changed;
    }
}
