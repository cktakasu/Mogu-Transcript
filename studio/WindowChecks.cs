using System;
using System.IO;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Threading;

namespace MoguStudio;

// Optional Windows-only smoke checks exercise real WPF layout and the packaged fonts.
public partial class Studio
{
    public async Task CheckWindows()
    {
        var window = band!;
        var report = Path.Combine(Path.GetTempPath(),"Mogu-Graphite-check.txt");
        try
        {
            using var log = new StreamWriter(report) { AutoFlush = true };
            log.WriteLine($"{DateTimeOffset.Now:u} WorkArea {SystemParameters.WorkArea}");
            Pause();
            foreach (var theme in StyleSet.All)
            foreach (string name in new[] { theme.English, theme.Japanese })
            {
                var family = StyleSet.Family(name);
                log.WriteLine($"{name} = {family.Source}");
            }
            foreach (var size in Enum.GetValues<BandSize>())
            foreach (int layout in new[] {0,1})
            {
                window.TestSize(size);
                LayoutChoice.SelectedIndex = layout;
                foreach (var (lesson,position) in new[] { (0,11.08), (1,36.55), (2,16.09), (2,40.15) })
                {
                    SetLesson(lesson);
                    Pause();
                    Jump(position);
                    await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
                    window.CheckBounds(size);
                    log.WriteLine($"{size} {layout} {Current.label} {position} {window.ActualWidth} x {window.ActualHeight}");
                }
            }
            Compare();
            await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
            double saved = time;
            ReturnToBand();
            await Dispatcher.Yield(DispatcherPriority.ApplicationIdle);
            if (saved != time || !window.IsVisible || IsVisible) throw new InvalidOperationException("Mode switch");
            log.WriteLine("PASS — geometry, typography resources and mode switch only. Visual review required.");
        }
        catch (Exception ex)
        {
            Environment.ExitCode = 1;
            File.AppendAllText(report, "FAIL " + ex);
        }
        finally { Application.Current.Shutdown(Environment.ExitCode); }
    }
}

public partial class Graphite
{
    internal void TestSize(BandSize value)
    {
        size = value;
        expanded = false;
        Fit(true);
    }

    internal void CheckBounds(BandSize value)
    {
        var area = SystemParameters.WorkArea;
        var expected = BandGeometry.Fit(value,false,area.Width,area.Height);
        if (Math.Abs(ActualHeight-expected.Height)>1.1 || Math.Abs(ActualWidth-expected.Width)>1.1 ||
            pane.ActualHeight < 1 || pane.ActualWidth < 1 || !IsVisible)
            throw new InvalidOperationException($"Unexpected layout: {value} {ActualWidth} x {ActualHeight}");
    }
}
