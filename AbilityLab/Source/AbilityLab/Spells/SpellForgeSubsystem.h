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

	/** Starts building a spell. There is only one model slot, so one spell at a time. */
	void BeginBuilding(const FString& Description);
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
	FString Status;
	FLinearColor StatusColor = FLinearColor::White;
	double StatusUntil = 0.0;
	int32 NewestSlot = INDEX_NONE;

	bool bTestRun = false;
	TArray<FString> TestDescriptions;
	int32 TestNextCast = 0;
	double TestTimer = 0.0;

	bool bUiTest = false;
	int32 UiTestStep = 0;
	double UiTestTimer = 0.0;
	int32 UiTestBuildFrames = 0;
	float UiTestLongestFrame = 0.f;
};
