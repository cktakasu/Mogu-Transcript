using System;
using System.Collections.Generic;
using System.Linq;

namespace MoguStudio;

public record Frame(double at, int group, string english, string japanese, string status, string[] flags);
public record Scene(string label, Frame[] frames)
{
    public double Duration => frames[^1].at + 2.5;

    // Both views sample the same absolute clock. Seeking never depends on the last UI tick.
    public Frame[] At(double time) => frames.Where(f => f.at <= time)
        .GroupBy(f => f.group).Select(g => g.Last()).ToArray();

    public static double Advance(double time, double delta, double end, bool loop) =>
        loop ? (time + delta) % end : Math.Min(time + delta, end);

    public static (string Before, string Change, string After) Diff(string old, string next)
    {
        int a = 0, b = 0, limit = Math.Min(old.Length, next.Length);
        while (a < limit && old[a] == next[a]) a++;
        while (a+b < limit && old[^(b+1)] == next[^(b+1)]) b++;
        if (a > 0 && a < next.Length && char.IsLowSurrogate(next[a])) a--;
        if (b > 0 && char.IsLowSurrogate(next[^b])) b--;
        return (next[..a], next[a..^b], next[^b..]);
    }
}

// Presentation layer input. Independent of the source of the subtitle events.
public record Revision(string Text, string Previous, double ChangedAt)
{
    public bool IsReplacement => Previous.Length > 0 && Text.Length > 0 &&
        !Text.StartsWith(Previous.TrimEnd(' ', '.', '。', ',', '、'), StringComparison.Ordinal);
    public double Tint(double now) => IsReplacement ?
        .20 * Math.Pow(Math.Clamp(1 - (now - ChangedAt) / .4, 0, 1), 2) : 0;
}

public record CaptionState(Frame Current, Revision English, Revision Japanese, double Started)
{
    public bool Warning => Current.flags.Length != 0 || Current.status.Contains("要確認");
    public bool HighlightJapanese => !Warning && Japanese.IsReplacement;
    public string Label => Current.status == "原文確定" && !Warning ? "" :
        string.Join("  ·  ", new[] { Warning ? "△  要確認" : Current.status }.Concat(Current.flags));

    public static CaptionState From(Frame[] revisions, Frame current)
    {
        int end = Array.IndexOf(revisions, current);
        Revision Language(Func<Frame, string> read)
        {
            int i = end;
            string value = read(current);
            while (i > 0 && read(revisions[i-1]) == value) i--;
            return new(value, i == 0 ? "" : read(revisions[i-1]), revisions[i].at);
        }
        return new(current, Language(f => f.english), Language(f => f.japanese), revisions[0].at);
    }
}

public enum BandSize { Slim, Standard, Comfort }

public static class BandGeometry
{
    public static BandSize Parse(string? saved) => saved switch
    {
        "Slim" => BandSize.Slim, "Comfort" => BandSize.Comfort, _ => BandSize.Standard
    };

    public static (double Width, double Height) Fit(BandSize size, bool expanded,
        double workWidth, double workHeight)
    {
        var (w,h) = size switch
        {
            BandSize.Slim => (1200,140), BandSize.Comfort => (1500,220), _ => (1400,180)
        };
        return (Math.Min(w, Math.Max(1,workWidth-32)),
            Math.Min(expanded ? 340 : h, Math.Max(1,workHeight-32)));
    }
}
