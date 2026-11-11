#pragma once

#include "CoreMinimal.h"

/** Frame times over a stretch of time: what the player saw while a spell was built, or just before. */
struct FSpellFrameSummary
{
	int32 Frames = 0;
	double MeanFps = 0.0;
	double P50Ms = 0.0;
	double P95Ms = 0.0;
	double P99Ms = 0.0;
	double MaxMs = 0.0;
	/** Frames slower than 33.3 ms, i.e. below 30 fps */
	int32 SlowFrames = 0;

	FString ToString() const;
};

/**
 *  Remembers every frame's time for the last minute, so the forge can say how smooth the game ran
 *  while the model built a spell, and just before (FF1).
 *
 *  A frame time here is the wall-clock time between two frames, as the player experiences it:
 *  game, rendering and waiting for the frame cap together. It doesn't split CPU from GPU time;
 *  Unreal's CSV profiler (csvprofile start/stop) can, if that's ever needed.
 */
class FSpellFrameRecorder
{
public:
	/** Called once per frame. */
	void Add(double NowSeconds, double FrameSeconds);

	/** The frames that ended between From and To (FPlatformTime::Seconds). */
	FSpellFrameSummary Summarize(double FromSeconds, double ToSeconds) const;

private:
	struct FFrame
	{
		double EndSeconds;
		double Seconds;
	};
	TArray<FFrame> Frames;
};
