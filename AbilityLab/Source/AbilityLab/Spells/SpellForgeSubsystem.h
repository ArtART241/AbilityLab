#pragma once

#include "CoreMinimal.h"
#include "SpellFrameStats.h"
#include "SpellInventory.h"
#include "Subsystems/WorldSubsystem.h"
#include "SpellForgeSubsystem.generated.h"

class APawn;
class APlayerController;
class ASpellAltar;
class FSpellLlmClient;
class SSpellHud;
class UGameViewportClient;
struct FSpellLlmResult;

/**
 *  The in-game flow from words to a spell (Iteration 2 of the spec):
 *
 *      click the altar -> type a description -> llama-server builds it while the game runs
 *      -> the validator checks it -> it lands in one of the five slots -> keys 1 to 5 cast it
 *
 *  Exists in every running game, in the editor and in the packaged build alike.
 *
 *  Two tests, for builds that have no one at the keyboard. Results end up in the log.
 *  With -SpellForgeTest: a fixed list of descriptions, without the altar and the text box,
 *  then all five slots are cast. With -SpellUiTest: the player's way, with made-up input from
 *  inside the game (so the desktop's mouse and keyboard stay free) and screenshots in
 *  Saved/SpellUiTest. It needs a real window, so no -nullrhi.
 *
 *  The unattended run for experiment E5 (FF1), started by scripts/run-e5.ps1:
 *      -SpellE5Out=<folder> -SpellE5Label=<name>   turns it on; every file starts with the label
 *      -SpellE5=<file>      descriptions, one per line: id <tab> level <tab> text
 *      -SpellE5Reps=3       every description this often, all of them once before the next round,
 *                           repetition n with seed 42 + n (as harness/run.py)
 *      -SpellE5Pause=15     seconds between the end of a spell and the next
 *      -SpellE5Warmup=20    seconds before measuring, for loading and shader compiling
 *      -SpellE5Idle=300     a baseline instead: no spells, just this many seconds of frames
 *  Writes <label>-spells.csv (one row per spell), <label>-frames.csv (every frame's time) and
 *  <label>-session.csv (the settings and when measuring began and ended), then quits.
 *  Spells aren't cast: the game stays idle around the model, so only the model's load differs.
 *
 *  For any run: -SpellMaxFPS=<n> sets the frame cap (0 = none, default 60), -SpellBorderless
 *  switches to borderless fullscreen at the desktop's resolution with VSync off (O8).
 */
UCLASS()
class USpellForgeSubsystem : public UTickableWorldSubsystem
{
	GENERATED_BODY()

public:

	virtual void OnWorldBeginPlay(UWorld& InWorld) override;
	virtual void Deinitialize() override;
	virtual void Tick(float DeltaTime) override;
	virtual TStatId GetStatId() const override;

	/** True while the player types a spell at the altar: other keys shouldn't act then. */
	bool IsTyping() const;

protected:

	/** Only running games, not the editor's level or asset previews */
	virtual bool DoesSupportWorldType(const EWorldType::Type WorldType) const override;

private:

	void SpawnAltar(UWorld& World);
	void CreateHud(UWorld& World);

	bool IsLookingAtAltar(const APlayerController* Controller, const APawn* Caster) const;

	void OpenPrompt(APlayerController* Controller);
	void ClosePrompt();
	void HandlePromptSubmitted(const FString& Text);
	void HandlePromptCancelled();

	/** Starts building a spell. There is only one model slot, so one spell at a time. Seed -1: none. */
	void BeginBuilding(const FString& Description, int64 Seed = -1);
	void HandleBuilt(const FSpellLlmResult& Result, FString Description);

	/**
	 *  FF1: one line per spell in the log and in Saved/SpellMeasurements.csv: the model that
	 *  answered, the timings, the verdict, the frame cap and window, and the frame times while the
	 *  spell was built and in the same stretch of time just before.
	 */
	void RecordMeasurement(const FSpellLlmResult& Result, const FString& Description, const FString& Verdict) const;

	void CastSlot(int32 Slot, APawn* Caster);
	void SetStatus(const FString& Text, const FLinearColor& Color);
	void UpdateHud(bool bLookingAtAltar);
	void TickTestRun(float DeltaTime, APawn* Caster);

	void ApplyDisplaySettings();
	void StartE5();
	void TickE5(double Now);
	void FinishE5(const FString& Why);
	void WriteE5Session(const TCHAR* Key, const FString& Value) const;
	void TickUiTest(float DeltaTime, APlayerController* Controller, APawn* Caster);
	void UiTestScreenshot(const TCHAR* Name) const;

	UPROPERTY()
	TObjectPtr<ASpellAltar> Altar;

	TSharedPtr<SSpellHud> Hud;
	TWeakObjectPtr<UGameViewportClient> HudViewport;
	TSharedPtr<FSpellLlmClient> Client;
	FSpellInventory Inventory;

	FString BuildingDescription;
	FSpellFrameRecorder FrameTimes;
	double BuildStartSeconds = 0.0;
	/** When the last spell finished: the "just before" frames of the next one never reach back past it. */
	double LastBuildEndSeconds = 0.0;
	FString Status;
	FLinearColor StatusColor = FLinearColor::White;
	double StatusUntil = 0.0;
	int32 NewestSlot = INDEX_NONE;

	bool bTestRun = false;
	TArray<FString> TestDescriptions;
	int32 TestNextCast = 0;
	double TestTimer = 0.0;

	struct FE5Item
	{
		FString Id;
		int32 Level = 0;
		FString Description;
		int32 Repetition = 0;
	};
	bool bE5 = false;
	FString E5Out;
	FString E5Label;
	TArray<FE5Item> E5Queue;
	int32 E5Index = 0;
	double E5PauseSeconds = 15.0;
	double E5WarmupSeconds = 20.0;
	double E5IdleSeconds = 0.0;
	double E5StartSeconds = 0.0;
	double E5MeasureSeconds = 0.0;  // when measuring began; 0 while warming up
	double E5NextSeconds = 0.0;
	TUniquePtr<FArchive> E5Frames;

	bool bUiTest = false;
	int32 UiTestStep = 0;
	double UiTestTimer = 0.0;
	int32 UiTestBuildFrames = 0;
	float UiTestLongestFrame = 0.f;
};
