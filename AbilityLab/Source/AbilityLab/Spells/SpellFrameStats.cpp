#include "SpellFrameStats.h"

#include "Algo/Count.h"

namespace
{
	/** Enough for the slowest spell seen so far (84 s with thinking) plus the stretch before it. */
	constexpr double KeepSeconds = 180.0;
	constexpr double SlowFrameMs = 1000.0 / 30.0;

	/** The value below which Share of the sorted values lie (nearest rank). */
	double Percentile(const TArray<double>& Sorted, double Share)
	{
		if (Sorted.IsEmpty())
		{
			return 0.0;
		}
		const int32 Index = FMath::Clamp(FMath::CeilToInt32(Share * Sorted.Num()) - 1, 0, Sorted.Num() - 1);
		return Sorted[Index];
	}
}

FString FSpellFrameSummary::ToString() const
{
	if (Frames == 0)
	{
		return TEXT("no frames");
	}
	return FString::Printf(TEXT("%d frames, %.1f fps, frame time p50 %.1f / p95 %.1f / p99 %.1f / max %.1f ms, %d slower than 33 ms"),
		Frames, MeanFps, P50Ms, P95Ms, P99Ms, MaxMs, SlowFrames);
}

void FSpellFrameRecorder::Add(double NowSeconds, double FrameSeconds)
{
	Frames.Add({ NowSeconds, FrameSeconds });
	const int32 Old = Frames.IndexOfByPredicate([NowSeconds](const FFrame& Frame) { return Frame.EndSeconds >= NowSeconds - KeepSeconds; });
	if (Old > 0)
	{
		Frames.RemoveAt(0, Old, EAllowShrinking::No);
	}
}

FSpellFrameSummary FSpellFrameRecorder::Summarize(double FromSeconds, double ToSeconds) const
{
	TArray<double> Ms;
	double Total = 0.0;
	for (const FFrame& Frame : Frames)
	{
		if (Frame.EndSeconds > FromSeconds && Frame.EndSeconds <= ToSeconds)
		{
			Ms.Add(Frame.Seconds * 1000.0);
			Total += Frame.Seconds;
		}
	}
	FSpellFrameSummary Summary;
	Summary.Frames = Ms.Num();
	if (Ms.IsEmpty())
	{
		return Summary;
	}
	Ms.Sort();
	Summary.MeanFps = Total > 0.0 ? Ms.Num() / Total : 0.0;
	Summary.P50Ms = Percentile(Ms, 0.50);
	Summary.P95Ms = Percentile(Ms, 0.95);
	Summary.P99Ms = Percentile(Ms, 0.99);
	Summary.MaxMs = Ms.Last();
	Summary.SlowFrames = Algo::CountIf(Ms, [](double Value) { return Value > SlowFrameMs; });
	return Summary;
}
