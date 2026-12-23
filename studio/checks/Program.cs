using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using MoguStudio;

static void Require(bool condition, string message)
{
    if (!condition) throw new Exception(message);
}
var scenes = JsonSerializer.Deserialize<Scene[]>(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "demo.json")))!;
Require(scenes.Length == 3, "Unexpected demo count");
foreach (var scene in scenes)
{
    Require(scene.frames.SequenceEqual(scene.frames.OrderBy(f => f.at)), "Event order");
    foreach (var point in scene.frames.Reverse())
    {
        foreach (var time in new[] {point.at, double.BitDecrement(point.at)})
        {
            var rows = scene.At(time);
            var expected = scene.frames.TakeWhile(f => f.at <= time).ToArray();
            Require(rows.Length == expected.Select(f => f.group).Distinct().Count(), "Row count");
            foreach (var row in rows)
            {
                Require(ReferenceEquals(row, expected.Last(f => f.group == row.group)), "Stale row");
                var prev = expected.LastOrDefault(f => f.group == row.group && f.at < row.at);
                var diff = Scene.Diff(prev?.japanese ?? "", row.japanese);
                Require(diff.Before + diff.Change + diff.After == row.japanese, "Diff changed text");
            }
        }
    }
    foreach (var rate in new[] {.25, .5, 1.0})
    {
        double step = .025 * rate;
        Require(Scene.Advance(1, step, scene.Duration, false) == 1+step, "Rate");
        Require(Scene.Advance(scene.Duration, step, scene.Duration, false) == scene.Duration, "Stop at end");
        Require(Math.Abs(Scene.Advance(scene.Duration, step, scene.Duration, true)-step)<1e-10, "Loop");
    }
    Console.WriteLine($"{scene.label} OK: {scene.frames.Length} updates");
}
Require(Scene.Diff("金曜に15台", "金曜に50台") == ("金曜に","50","台"), "Quantity");
Require(Scene.Diff("📖", "📙") == ("","📙",""), "Split surrogate");

foreach (var size in Enum.GetValues<BandSize>())
{
    Require(BandGeometry.Parse(size.ToString()) == size, "Restore selection");
    foreach (var scale in new[] {1,1.25,1.5})
    {
        double w = 1920/scale, h = 1040/scale;
        var normal = BandGeometry.Fit(size,false,w,h);
        var open = BandGeometry.Fit(size,true,w,h);
        Require(normal.Width <= w-32 && normal.Height <= h-32, "Outside work area");
        Require(normal.Width == open.Width && normal.Height < open.Height, "Expand height only");
        Require(open.Height <= h-32 && open.Height <= 340, "Expanded bounds");
    }
}
Require(BandGeometry.Parse("broken") == BandSize.Standard, "Bad preference");
Require(BandGeometry.Fit(BandSize.Slim,false,1920,1040) == (1200,140), "Slim");
Require(BandGeometry.Fit(BandSize.Standard,false,1920,1040) == (1400,180), "Standard");
Require(BandGeometry.Fit(BandSize.Comfort,false,1920,1040) == (1500,220), "Comfort");

var states = scenes.SelectMany(s => s.frames.GroupBy(f => f.group))
    .SelectMany(g => g.Select(f => CaptionState.From(g.ToArray(),f))).ToArray();
Require(states.Length == 181, "Reference fixture");
foreach (var s in states)
{
    Require(s.English.Text == s.Current.english && s.Japanese.Text == s.Current.japanese, "Lost text");
    Require(s.English.ChangedAt <= s.Current.at && s.Japanese.ChangedAt <= s.Current.at, "Future change");
    foreach (var flag in s.Current.flags)
        Require(s.Warning && s.Label.Contains(flag) && !s.HighlightJapanese, "Missing warning priority");
}
var correction = scenes[0].At(11.08).Last();
var warning = states.Single(s => ReferenceEquals(s.Current,correction));
Require(warning.English.Text.Contains("50 units, not 15") && warning.Label.Contains("15の否定を確認"), "Negation");
Require(scenes[0].At(11.08).Length == 3, "Keep earlier utterance");
Require(scenes[2].At(16.09).Last().flags.Any(f => f.Contains("正午")), "Noon");
Frame[] edits = [
    new(1,1,"Ship 15","15台","暫定",[]),
    new(2,1,"Ship 50","15台","暫定",[]),
    new(2.2,1,"Ship 50","50台","暫定",[]),
    new(2.3,1,"Ship 50 units","50台","原文確定",[])];
var translated = CaptionState.From(edits, edits[2]);
Require(translated.English.ChangedAt == 2 && translated.Japanese.ChangedAt == 2.2,"Independent timing");
Require(translated.English.Tint(2.5) == 0 && translated.Japanese.Tint(2.5) > 0, "400ms fade");
Require(!CaptionState.From(edits, edits[3]).English.IsReplacement, "Quiet append");
Console.WriteLine("Graphite OK: sizes, restore, change tracking, warnings, timestamps");
